# SPDX-License-Identifier: AGPL-3.0-only
"""Positive readback and discriminating controls for the slot run receipt reader."""

import ast
from contextlib import contextmanager, suppress
from copy import deepcopy
from functools import cache
from hashlib import sha256
from importlib.util import find_spec
from io import BytesIO, StringIO
import json
import os
from pathlib import Path
import pwd
import random
import re
import site
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from uuid import uuid4

if __package__:
    from . import runtime_trace, slot_receipts
else:  # unittest discovery imports this directory as the top level
    import runtime_trace
    import slot_receipts


COMPONENT = Path(__file__).resolve().parents[3]
# Git tree at 6b2cb75ff, whose accepted tests supply the fixture assignments.
TREE = "764b9a8cc7ffa170a8751d4095559294a21df9bd"
OTHER_TREE = "fedcba9876543210fedcba9876543210fedcba98"
RUNNER = "components/video-rea/slot_host/retention_fixture/run.py"
WORKSPACE = "/home/OPERATOR/.local/state/rea-retention"
SCHEMA_DIGEST = "a3" * 32
MANIFEST_DIGEST = "c7" * 32
# Digests of the accepted fixture's two normalized requests [CITED: slot_host/projections/tests/
# test_projected_refusal_readback.py]. test_readback_digests_are_the_accepted_normalization recomputes both.
REQUEST_DIGEST = "2a84028b24930a76052814791c2402d354c355621b4b6d21720006fb8288857f"
INSPECT_DIGEST = "8a7d167bdc9df11c63ea18d31cbf6cbbe234cbeb2a52763251ceaa238ab5a3dd"
# The carrier envelope digest of the parked fixture request; a reply must not name it.
ENVELOPE_DIGEST = "78b0603b041722403cffffe42a55b46169d3fe5eb8be00e376d9bcaa7574ca79"
# The inspect envelope digest is another well-formed digest a reply must not name.
INSPECT_ENVELOPE_DIGEST = "250430b38b8a28360582f38dc62ff360fb185f3b1248ec1cf5149ea25375db83"
EXACT = slot_receipts.EXACT_BINDING
READBACK = slot_receipts.REFUSAL_READBACK
EXACT_TEST = slot_receipts.CONTRACTS[EXACT]["test"]
READBACK_TEST = slot_receipts.CONTRACTS[READBACK]["test"]
EXACT_MODULE = EXACT_TEST.split(".Q2AdmissionTests")[0]
READBACK_MODULE = READBACK_TEST.split(".ProjectedRefusalReadbackTests")[0]
ALPHA = EXACT_MODULE + ".Q2AdmissionTests.test_corrupt_q1_receipt_and_legacy_replay_fail_matrix"
BETA = EXACT_MODULE + ".Q2AdmissionTests.test_exact_fixture_identities_still_leave_production_parked"
EXTRA = EXACT_MODULE + ".Q2AdmissionTests.test_unexpected"
# One checked-in live stub run.py allows to skip, and the exact reason it allows for it [CITED:
# slot_host/retention_fixture/run.py]. Another case of the same class is allowlisted under owner T05.
STUB_MODULE = "slot_host.runtime.tests.test_owner_handoff"
STUB_CASE = STUB_MODULE + ".U12Handoff"
STUB = STUB_CASE + ".test_live_retention_readback_owner_pending"
STUB_REASON = "owner-pending: T01"
DISCOVER_ALL = "."
# The ten live gates of the accepted admission gate, in its order.
LIVE_GATES = (
    "owner-selected installation and pinned capable provider",
    "production v2 exchange generation",
    "ConformanceReceipt",
    "independent retained readback",
    "separate host qualification",
    "MAIN enrolment",
    "Tools T03/T05/T06 exact-operation retention",
    "LocalOpenPolicy / rea.live_activation/v2",
    "re.provenance-decision/v1 and executable custody",
    "Toro U15 exact-operation receipt (joint route)",
)
# The two carrier substitutions of each mcp_tool and host_composition operation. Both refuse under
# fixture_carrier_mismatch; only the substitution tells them apart [CITED: slot_host/adapters/rea/tests/
# test_q2_admission.py].
SHARED = {
    ("rust-anything", "replay"): ("carrier.mini_tool", "carrier.native_call"),
    ("rust-anything", "compare"): ("carrier.mini_tool", "carrier.native_call"),
    ("craft-anything", "record"): ("carrier.mini_tool", "carrier.native_call"),
    ("craft-anything", "replay"): ("carrier.mini_tool", "carrier.native_call"),
    ("craft-anything", "compare"): ("carrier.mini_tool", "carrier.native_call"),
    ("rea", "record"): ("carrier.tool", "carrier.framing"),
    ("rea", "replay"): ("carrier.mini_tool", "carrier.native_call"),
    ("rea", "compare"): ("carrier.tool", "carrier.framing"),
}
# The attempt of the correct binding, as the receipt names its window.
CORRECT = slot_receipts.CORRECT
# What a window is bound to beyond its name: the adapter, the wire, the carrier and the adverse input.
BOUND = ("adapter_id", "wire", "carrier", "adverse")
# A refused attempt leaves its observation unused, and the aggregate no longer derives from nine attempts.
ORPHAN = ("WINDOW_UNUSED", "STARTS_NOT_ZERO")
# The audit events the accepted case counts as a start or an effect [CITED: slot_host/adapters/rea/tests/
# test_q2_admission.py]. This module's own witness records the same ones while a round trip runs.
LAUNCH_EVENTS = frozenset({"subprocess.Popen", "os.exec", "os.posix_spawn", "os.system", "os.fork", "os.forkpty"})
# The accepted case's own control path: it cannot name an executable [CITED: same case].
CONTROL_PATH = "/dev/null/q2-audit-control"
_TRACE = None
_STAGES = None
_OBSERVED = None
REMOVE = object()
# Values a damaged envelope can carry where a bound field belongs.
HOSTILE = (None, True, False, 0, 1, -1, 2 ** 70, 1.5, "", " ", "PASS", "AUSENTE", "\ud800", "0" * 40, [], {},
           [None] * 50, {"status": "PASS"}, [[[[[[[[[[1]]]]]]]]]], "PASS [MEASURED]", "0" * 64, "\n", "{}\n")


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def digest(text):
    return sha256(text.encode("utf-8")).hexdigest()


def assigned(source, name, **names):
    """The value of one module-level assignment of an accepted source, evaluated as the source states it.

    Only that single assignment is compiled: a literal, a table comprehension or a
    regular expression over literals, with no builtins beyond those named.
    """
    node = next(node for node in ast.parse(source).body if isinstance(node, ast.Assign)
                and any(isinstance(target, ast.Name) and target.id == name for target in node.targets))
    scope = {"__builtins__": {}, **names}
    exec(compile(ast.Module(body=[node], type_ignores=[]), f"<{name}>", "exec"), scope)
    return scope[name]


def calls(node, name):
    """Every call of one name under one syntax node, in source order."""
    found = [item for item in ast.walk(node) if isinstance(item, ast.Call)
             and isinstance(item.func, ast.Name) and item.func.id == name]
    return sorted(found, key=lambda item: (item.lineno, item.col_offset))


def method(source, case, name):
    """One method of one class of an accepted source, as its syntax tree."""
    klass = next(node for node in ast.parse(source).body if isinstance(node, ast.ClassDef) and node.name == case)
    return next(node for node in klass.body if isinstance(node, ast.FunctionDef) and node.name == name)


def expression(text):
    """Comparison form of one Python expression: its syntax tree without positions or field names."""
    return ast.dump(ast.parse(text, mode="eval").body, annotate_fields=False)


def accepted(*relative):
    return COMPONENT.joinpath(*relative).read_text(encoding="utf-8")


def report(*ids, discover=None, skip=(), ordered=None):
    """One terminal run.py line, in the key order run.py prints it.

    ``discover`` is a root run.py admits: it then names no module. Without it the
    line reports the modules the cases belong to.
    """
    started = list(ordered) if ordered is not None else [*ids, *(entry["id"] for entry in skip)]
    fields = {
        "status": "PASS", "reason": "OK", "reasons": [], "discover": discover,
        "modules": [] if discover is not None else list(dict.fromkeys(case.rsplit(".", 2)[0] for case in started)),
        "assigned": len(started), "tests_run": len(started), "passed": len(started) - len(skip),
        "skipped": len(skip), "skip_reasons": list(skip), "errors": 0, "failures": 0,
        "expected_failures": 0, "unexpected_successes": 0,
        "assigned_ids": started, "started_ids": list(started), "missing_ids": [], "unexpected_ids": [],
    }
    return json.dumps(fields) + "\n"


def runner_argv(*modules, discover=None):
    selection = modules if discover is None else ("--discover", discover)
    return ["python3", "-IB", RUNNER, "--workspace", WORKSPACE, *selection]


def run_name(modules, discover):
    return "run-" + (discover if discover is not None else modules[0])


def run(line, contracts, *modules, discover=None):
    """Build an envelope run for synthetic report and receipt mutations."""
    capture = {"run_id": run_name(modules, discover), "tree": TREE,
               "argv": runner_argv(*modules, discover=discover), "rc": 0, "report": line}
    return recorded_run(capture, contracts, ["os.exec"])


def recorded_run(capture, contracts, control):
    command = " ".join(capture["argv"])
    binding = {"run_id": capture["run_id"], "tree": capture["tree"],
               "command_sha256": digest(command), "report_sha256": digest(capture["report"])}
    return {
        **binding, "command": command, "rc": capture["rc"], "report": capture["report"],
        "zero_start": {**binding, "process_starts": 0, "events": [],
                       "effect_dispatches": 0, "control": control},
        "contracts": contracts,
    }


def runner_suite(modules, discover):
    if str(COMPONENT) not in sys.path:
        sys.path.insert(0, str(COMPONENT))
    from slot_host.retention_fixture import run as runner

    suite = runner._load_suite(COMPONENT, modules, discover)
    finder = runner._FixtureFinder(runner._SOURCE, COMPONENT, tools_tests=False)
    return runner, suite, runner._assigned_ids(suite, finder)


@cache
def collected(*modules, discover=None):
    return tuple(runner_suite(modules, discover)[2])


def fixture_capture(*modules, discover=None, skip=()):
    ids = collected(*modules, discover=discover)
    return {"tree": TREE, "run_id": run_name(modules, discover), "argv": runner_argv(*modules, discover=discover),
            "rc": 0, "report": report(discover=discover, skip=skip, ordered=ids), "assigned_ids": list(ids)}


def exact_run():
    """The default fixture run context is known before its observed trips start."""
    return run(fixture_capture(EXACT_MODULE)["report"], {}, EXACT_MODULE)


def attempts_of(slot, operation):
    """The substitutions the reader requires of one operation, in its order."""
    return [attempt[0] for attempt in slot_receipts.ATTEMPTS[slot, operation]]


def window(slot, operation, substitution):
    """The window the receipt binds to one attempt: the correct binding's, or one substitution's."""
    carried = record_of(envelope(), slot, operation)
    if substitution == CORRECT:
        return deepcopy(carried["window"])
    return deepcopy(next(row["window"] for row in carried["refusals"] if row["substitution"] == substitution))


def row_of(substitution):
    """One substitution's row as the accepted case was observed making it, window included.

    It is read from the operation that makes the substitution.
    """
    for other in assignments():
        for row in refusals_of(envelope(), *other):
            if row["substitution"] == substitution:
                return deepcopy(row)
    raise AssertionError(f"no operation makes the substitution {substitution!r}")


def _trace(event, _args):
    """This module's start witness. It records what a round trip raised; it never raises."""
    if _TRACE is not None and (event in LAUNCH_EVENTS or event.startswith("socket.")):
        _TRACE.append(event)


sys.addaudithook(_trace)


_KINDS = (staticmethod, classmethod)


def _stage(name, attribute):
    """One gate stage, wrapped so that each call is recorded before it runs. It keeps its kind of method."""
    method = attribute.__func__ if isinstance(attribute, _KINDS) else attribute

    def call(*arguments, **keywords):
        if _STAGES is not None:
            _STAGES.append(name)
        return method(*arguments, **keywords)

    return type(attribute)(call) if isinstance(attribute, _KINDS) else call


def observed():
    """Retain the default run's fixture evidence once per process."""
    global _OBSERVED
    if _OBSERVED is None:
        _OBSERVED = observe_run(exact_run())
    return _OBSERVED


def observe_run(run):
    """Run only the accepted exact-binding case for a synthetic receipt test."""
    if str(COMPONENT) not in sys.path:
        sys.path.insert(0, str(COMPONENT))
    from slot_host.adapters.rea.tests import test_q2_admission as fixture

    binding = {name: run[name] for name in ("tree", "run_id", "command_sha256", "report_sha256")}
    with observe_windows(binding) as observed:
        case = fixture.Q2AdmissionTests(EXACT_TEST.rsplit(".", 1)[-1])
        result = unittest.TextTestRunner(stream=StringIO()).run(unittest.TestSuite([case]))
    if not result.wasSuccessful():
        raise AssertionError(result.errors + result.failures)
    return {**observed, "retained": observed["windows"]}


@contextmanager
def observe_windows(binding):
    """Observe the synthetic transports and record each window before the gate returns."""
    global _TRACE
    from slot_host.adapters.rea import admission

    control = []
    _TRACE = control
    try:
        # The path cannot name an executable, so the attempt stops at the operating system.
        with suppress(OSError):
            os.execv(CONTROL_PATH, ["q2-audit-control"])
    finally:
        _TRACE = None
    rounds, windows = [], []
    first = {}
    preflight = admission.AdmissionGate.preflight_fixture
    gates = admission.AdmissionGate

    def spy(gate, operation_id, transport, *, fixture_transport, effect_dispatch, argv=None, **evidence):
        global _TRACE, _STAGES
        events, stages = [], []
        _TRACE, _STAGES = events, stages
        try:
            result = preflight(gate, operation_id, transport, fixture_transport=fixture_transport,
                               effect_dispatch=effect_dispatch, argv=argv, **evidence)
        finally:
            _TRACE, _STAGES = None, None
        trip = {
            "slot": gate._slot_id, "operation": operation_id, "wire": transport, "argv": argv,
            "adapter_id": evidence["binding"].adapter_id,
            "asked": [list(call.args) for call in fixture_transport.call_args_list],
            "echo": fixture_transport.return_value, "events": events,
            "effect_dispatches": effect_dispatch.call_count, "stages": stages, "inputs": evidence,
            "result": result,
        }
        rounds.append(trip)
        slot, operation = trip["slot"], trip["operation"]
        correct = first.setdefault((slot, operation), trip)
        adverse = {} if trip is correct else offered(trip, correct)
        substitution = CORRECT if trip is correct else named(slot, operation, result["reason"], adverse)
        carrier = framed((trip["asked"] or correct["asked"])[0][3])
        windows.append({**binding, "window": measured(trip, substitution, adverse, carrier)})
        return result

    admission.AdmissionGate.preflight_fixture = spy
    try:
        # The case wraps the three stages itself; it wraps these records, which call through.
        # Each record is read from the class dictionary, so a static stage stays static.
        with patch.object(gates, "_production_park", _stage("main", gates.__dict__["_production_park"])), \
                patch.object(gates, "_matches_readback", _stage("readback", gates.__dict__["_matches_readback"])), \
                patch.object(admission, "live_admission", _stage("launch", admission.live_admission)):
            yield {"control": control, "rounds": rounds, "windows": windows}
    finally:
        admission.AdmissionGate.preflight_fixture = preflight


def record_fixture_child(binding, script, *selection):
    """Wrap the accepted runner's suite execution inside its fixture child."""
    from runpy import run_path

    child = run_path(script)["_child"]
    runner = child.__globals__
    execute_suite = runner["_execute_suite"]

    def execute(suite, assigned, modules, discover):
        record = {"assigned_ids": list(assigned)}
        exact_case = next((case for case in runner["_test_cases"](suite)
                           if case.id() == EXACT_TEST), None)
        if exact_case is None:
            result = execute_suite(suite, assigned, modules, discover)
        else:
            method_name = EXACT_TEST.rsplit(".", 1)[-1]
            method = getattr(exact_case, method_name)

            def witnessed():
                with observe_windows(binding) as witness:
                    method()
                record.update(control=witness["control"], windows=witness["windows"],
                              evidence=exact_binding(witness["rounds"]))

            with patch.object(exact_case, method_name, witnessed):
                result = execute_suite(suite, assigned, modules, discover)
        with (Path(WORKSPACE) / "observed.json").open("x", encoding="utf-8") as stream:
            json.dump(record, stream)
        return result

    runner["_execute_suite"] = execute
    raise SystemExit(child(*selection))


def execute_fixture(*modules, discover=None):
    """Capture a real fixture invocation in a private workspace and network namespace."""
    root = COMPONENT.parents[1]
    git = ["git", "--no-optional-locks", "-C", str(root)]
    if subprocess.check_output([*git, "status", "--porcelain", "--untracked-files=all", "--",
                                str(COMPONENT / "slot_host")]):
        raise AssertionError("fixture sources differ from the checkout tree")
    tree = subprocess.check_output([*git, "rev-parse", "HEAD^{tree}"], text=True).strip()
    git_dir = subprocess.check_output(
        [*git, "rev-parse", "--path-format=absolute", "--git-common-dir"], text=True,
    ).strip()
    if str(COMPONENT) not in sys.path:
        sys.path.insert(0, str(COMPONENT))
    from slot_host.retention_fixture import run as runner

    argv = runner_argv(*modules, discover=discover)
    identity = {"tree": tree, "run_id": uuid4().hex}
    surface = Path(__file__).resolve().parent
    bootstrap = f"""
import sys

sys.stdout = sys.stderr
sys.path.insert(0, {str(surface)!r})
from test_slot_receipts import record_fixture_child
sys.path.pop(0)
"""
    # Instrument only the runner's entry in this namespace. Keep its real argv,
    # CLI, staging, child wait, report publication and exit intact.
    hook = f"""
import json
from hashlib import sha256
from pathlib import Path
import sys

def observe_runner_entry(frame, event, _arg):
    if (event == "call" and frame.f_code.co_name == "main"
            and frame.f_globals.get("__file__") == {str(root / RUNNER)!r}):
        sys.setprofile(None)
        with (Path({WORKSPACE!r}) / "argv.json").open("x", encoding="utf-8") as stream:
            json.dump(sys.orig_argv, stream)
        binding = {identity!r}
        binding["command_sha256"] = sha256(" ".join(sys.orig_argv).encode("utf-8")).hexdigest()
        frame.f_globals["_BOOTSTRAP"] = {bootstrap!r} + (
            "record_fixture_child(" + repr(binding) + ", *sys.argv[1:])\\n")

if sys.argv[0] == {RUNNER!r}:
    sys.setprofile(observe_runner_entry)
"""
    with TemporaryDirectory(dir=surface) as scratch:
        workspace = Path(scratch) / "workspace"
        workspace.mkdir(mode=0o700)
        startup = Path(find_spec("sitecustomize").origin).resolve(strict=True)
        instrumented = Path(scratch) / "sitecustomize.py"
        instrumented.write_bytes(startup.read_bytes() + b"\n" + hook.encode("utf-8"))
        user_site = Path(site.getusersitepackages())
        fixture_site = Path(pwd.getpwuid(0).pw_dir) / user_site.relative_to(Path.home())
        sandbox = ["bwrap", "--unshare-user", "--uid", "0", "--gid", "0",
                   "--unshare-net", "--unshare-pid", "--cap-add", "ALL", "--die-with-parent",
                   "--ro-bind", "/usr", "/usr", "--symlink", "usr/bin", "/bin",
                   "--symlink", "usr/lib", "/lib", "--ro-bind", "/etc", "/etc",
                   "--dev", "/dev", "--proc", "/proc", "--ro-bind", str(root), str(root),
                   "--ro-bind", git_dir, git_dir,
                   "--ro-bind", str(runner._SOURCE), str(runner._SOURCE),
                   "--ro-bind", str(user_site), str(fixture_site),
                   "--ro-bind", str(instrumented), str(startup),
                   "--bind", str(workspace), WORKSPACE, "--chdir", str(root)]
        if discover == "slot_host/adapters/rea/tests":
            # QSTAMPBUF writes disposable exports beside its fixtures. Give it a
            # copy from the exact checkout tree and leave the source mounted read-only.
            adapter = COMPONENT / "slot_host" / "adapters" / "rea"
            snapshot = Path(scratch) / "adapter"
            archive = subprocess.check_output([*git, "archive", f"{tree}:{adapter.relative_to(root)}"])
            with tarfile.open(fileobj=BytesIO(archive)) as files:
                files.extractall(snapshot, filter="data")
            sandbox.extend(("--bind", str(snapshot), str(adapter)))
        result = subprocess.run([*sandbox, *argv], cwd=root, capture_output=True, check=False)
        if result.returncode:
            raise AssertionError((result.returncode, result.stdout[:2000], result.stderr[-16000:]))
        captured_argv = json.loads((workspace / "argv.json").read_bytes())
        retained = json.loads((workspace / "observed.json").read_bytes())
    report = slot_receipts.terminal_report(result.stdout.decode("utf-8"))
    capture = {**identity, "argv": captured_argv,
               "rc": result.returncode, "report": report, "assigned_ids": retained.pop("assigned_ids")}
    # The observer already bound the tree, command and invocation while measuring.
    # The terminal digest becomes available only after that invocation has exited.
    for window in retained.get("windows", []):
        window["report_sha256"] = digest(report)
    return capture, retained


@cache
def measured_fixture(*modules, discover=None):
    return execute_fixture(*modules, discover=discover)


def attempted(rounds):
    """The observed round trips of each operation, the correct binding first."""
    groups = {}
    for trip in rounds:
        groups.setdefault((trip["slot"], trip["operation"]), []).append(trip)
    return groups


def framed(value):
    """A carrier or an echo as the envelope carries it: text for bytes, a list for a tuple."""
    return value.decode() if type(value) is bytes else [*value] if type(value) is tuple else value


def measured(trip, substitution, adverse, carrier):
    return {"route": f"ext.{trip['slot']}.{trip['operation']}", "adapter_id": trip["adapter_id"],
            "substitution": substitution, "wire": trip["wire"], "carrier": carrier, "adverse": adverse,
            "events": list(trip["events"]), "effect_dispatches": trip["effect_dispatches"]}


def offered(trip, correct):
    """The adverse input one round trip offered, as observed beside the correct binding's round trip."""
    if trip["wire"] != correct["wire"]:
        # Another wire. The gate refuses it before it asks its transport anything.
        return {"wire": trip["wire"]}
    if trip["argv"] != correct["argv"]:
        # An argv the carrier cannot frame. The transport is not asked.
        return {"argv": list(trip["argv"])}
    if not trip["asked"]:
        raise AssertionError("a round trip on the declared wire never reached its transport")
    if trip["echo"] != correct["echo"]:
        # The transport was asked for the framed carrier and answered with another.
        return {"response": framed(trip["echo"])}
    # An identity substitution leaves the carrier alone and changes the inputs it names.
    mine, theirs = trip["inputs"], correct["inputs"]
    adverse = {}
    if mine["binding"] is not theirs["binding"]:
        adverse["binding"] = {"installation_ref": mine["binding"].installation_ref}
        if mine["owner"].binding is mine["binding"]:
            adverse["owner"] = {"binding": {"installation_ref": mine["owner"].binding.installation_ref}}
    if mine["inspector"] is not theirs["inspector"]:
        if mine["inspector"].principal != theirs["inspector"].principal:
            raise AssertionError("a substituted inspector changed principal")
        adverse["inspector"] = "reissued"
    if mine["now"] is not theirs["now"]:
        if mine["now"] != mine["conformance"].expires_at:
            raise AssertionError("a substituted clock is not at the receipt's expiry")
        adverse["now"] = "expires_at"
    index = {key: value for key, value in mine["readback"].index.items()
             if theirs["readback"].index[key] != value}
    if index:
        adverse["readback"] = {"index": index}
    if not adverse:
        raise AssertionError("a substituted round trip offered no adverse input")
    return adverse


def named(slot, operation, reason, adverse):
    """The name of the one table row whose reason and adverse input a round trip was observed to offer."""
    names = [name for name, expected, table in slot_receipts.ATTEMPTS[slot, operation]
             if expected == reason and canonical(table) == canonical(adverse)]
    if len(names) != 1:
        raise AssertionError(f"ext.{slot}.{operation} was observed offering {reason} with {adverse!r}")
    return names[0]


def gates_without(gate):
    """The ten AUSENTE gates with one name missing."""
    return {name: "AUSENTE" for name in LIVE_GATES if name != gate}


def gates_renamed(gate):
    """The ten AUSENTE values under their names, with one name changed."""
    return {(gate + " " if name == gate else name): "AUSENTE" for name in LIVE_GATES}


def slot_on_every_face(document, slot):
    """Name another slot on the receipt, the local diagnostic and both inspect replies."""
    document = deepcopy(document)
    record = evidence(document, 1, READBACK)
    record["slot_id"] = slot
    for entry in record["origins"]["local"]["faces"].values():
        notes = entry["reply"]["not_verified"]
        published = json.loads(notes[1][len(slot_receipts.DIAGNOSTIC_PREFIX):])
        published["next_action"]["arguments"]["slot_id"] = slot
        notes[1] = slot_receipts.DIAGNOSTIC_PREFIX + canonical(published)
    for entry in record["readback"]["faces"].values():
        entry["reply"]["result"]["payload"]["slot"]["slot_id"] = slot
    return redeliver(document)


def exact_binding(rounds=None):
    """SLOT_EXACT_BINDING_B2 as the accepted case was observed. No zero in it is a literal.

    Each operation's rows, windows, observations and aggregate come from its round
    trips: what the gate returned, on which wire, what it asked its transport and what
    the transport answered, and what this module's witness measured. A round trip that
    offered nothing the reader's table describes fails here.
    """
    slots = {}
    for (slot, operation), own in attempted(observed()["rounds"] if rounds is None else rounds).items():
        correct, *substituted = own
        manifest = json.loads(accepted("slot_host", "adapters", slot, f"{slot}.slot.json"))
        binding = next(row for row in manifest["operations"] if row["id"] == operation)
        result = correct["result"]
        # Every round trip that reached its transport was asked for the carrier the operation frames.
        carrier = framed(correct["asked"][0][3])

        rows = []
        for trip in substituted:
            adverse = offered(trip, correct)
            name = named(slot, operation, trip["result"]["reason"], adverse)
            answer = trip["result"]
            rows.append({
                "substitution": name, "reason": answer["reason"], "wire": trip["wire"],
                "transport_reached": trip["asked"] != [], "adverse": adverse,
                "installation_status": answer["installation_status"], "live_status": answer["live_status"],
                "live_admission_receipt": answer["live_admission_receipt"], "promotion": answer["promotion"],
                "status": answer.get("status"), "rc": answer.get("rc"),
                "window": measured(trip, name, adverse, carrier),
            })
        windows = [measured(correct, CORRECT, {}, carrier), *(row["window"] for row in rows)]
        slots.setdefault(slot, {
            "transport": manifest["transport"]["kind"], "framing": manifest["transport"]["framing"],
            "adapter_id": manifest["capabilities"]["adapter_identity"]["adapter_id"],
            "status": manifest["status"], "operations": {}})["operations"][operation] = {
            "route": f"ext.{slot}.{operation}", "binding": binding["binding"],
            "parked": {
                **{name: result[name] for name in ("reason", "installation_status", "live_status",
                                                   "live_admission_receipt", "promotion")},
                "stages": list(correct["stages"]), "main_enrolment": dict(result["main_enrolment"]),
                "live_gates": dict(result["live_gates"])},
            "window": windows[0], "refusals": rows, "observations": deepcopy(windows),
            "starts": {"windows": len(windows), "events": [event for trip in own for event in trip["events"]],
                       "effect_dispatches": sum(trip["effect_dispatches"] for trip in own)},
        }
    return {"slots": slots}


def diagnostic():
    return {
        "code": slot_receipts.PARKED, "request_id": slot_receipts.REQUEST_ID,
        "route_id": slot_receipts.RECORD, "request_sha256": slot_receipts.REQUEST_DIGEST,
        "reply_schema_sha256": SCHEMA_DIGEST, "exchange_generation": None,
        "failed_predicate": slot_receipts.PREDICATE,
        "next_action": {
            "route_id": slot_receipts.INSPECT,
            "arguments": {"request_id": slot_receipts.READBACK_ID, "slot_id": "rea",
                          "installation_ref": slot_receipts.TARGET_INSTALLATION},
        },
        "retry_condition": dict(slot_receipts.RETRY),
    }


def reply(request_id, code, ok, result, effective, notes):
    return {"schema": slot_receipts.REPLY_SCHEMA, "request_id": request_id, "op": slot_receipts.REPLY_OP,
            "ok": ok, "code": code, "result": result, "effective_request_sha256": effective,
            "evidence": [], "not_verified": notes}


def delivery(face, reply):
    """The carrier's own delivery of one reply."""
    if face == "cli":
        return {"exit": slot_receipts.CLI_EXIT[reply["code"]], "stdout": canonical(reply) + "\n",
                "stderr": "".join(f"{note}\n" for note in reply["not_verified"])}
    return {"is_error": reply["ok"] is not True, "text": canonical(reply)}


def carried(face, reply):
    return {"reply": reply} if face == "json" else {"reply": reply, "delivery": delivery(face, reply)}


def refusal_readback():
    origins = {}
    for origin in slot_receipts.ORIGINS:
        notes = [slot_receipts.RETENTION_UNAVAILABLE]
        if origin == "local":
            notes.append(slot_receipts.DIAGNOSTIC_PREFIX + canonical(diagnostic()))
        answer = reply(slot_receipts.REQUEST_ID, slot_receipts.PARKED, False, {}, slot_receipts.REQUEST_DIGEST,
                       notes)
        origins[origin] = {"faces": {face: carried(face, deepcopy(answer)) for face in slot_receipts.FACES}}
    inspected = reply(slot_receipts.READBACK_ID, "OK", True, {
        "kind": "host_result", "outside_capsule": True,
        "payload": {"slot": {"slot_id": "rea", "manifest_digest": MANIFEST_DIGEST},
                    "installation_refs": ["local-1", "local-2"],
                    "selected_installation_ref": slot_receipts.TARGET_INSTALLATION,
                    "conformance_receipt_ref": None, "unresolved_conformance_refs": []},
    }, INSPECT_DIGEST, [])
    return {
        "slot_id": "rea", "route": slot_receipts.RECORD, "request_id": slot_receipts.REQUEST_ID,
        "installations": ["local-1", "local-2"], "default_installation": slot_receipts.DEFAULT_INSTALLATION,
        "target_installation": slot_receipts.TARGET_INSTALLATION,
        "reason": slot_receipts.RETENTION_UNAVAILABLE, "origins": origins,
        "readback": {"route": slot_receipts.INSPECT, "faces": {
            face: carried(face, deepcopy(inspected)) for face in slot_receipts.READBACK_FACES}},
        "starts": {"windows": slot_receipts.WINDOWS, "events": [], "effect_dispatches": 0},
    }


def envelope_head(tree):
    return {
        "schema": slot_receipts.SCHEMA, "scope": slot_receipts.SCOPE, "tree": tree,
        "live": {"installation_status": "not_installed", "live_status": slot_receipts.PARKED,
                 "live_admission_receipt": "AUSENTE", "promotion": False},
    }


def envelope(rounds=None):
    """The fixture envelope for receipt mutations."""
    return {
        **envelope_head(TREE),
        "runs": [dict(exact_run(), contracts={EXACT: exact_binding(rounds)}),
                 run(fixture_capture(READBACK_MODULE)["report"], {READBACK: refusal_readback()}, READBACK_MODULE)],
    }


def measured_discovery():
    capture, witness = measured_fixture(discover="slot_host/adapters/rea/tests")
    joint, joint_witness = measured_fixture(EXACT_MODULE, READBACK_MODULE)
    document = {
        **envelope_head(capture["tree"]),
        "runs": [recorded_run(capture, {EXACT: witness["evidence"]}, witness["control"]),
                 recorded_run(joint, {READBACK: refusal_readback()}, joint_witness["control"])],
    }
    return document, {"runner_captures": [capture, joint], "observations": witness["windows"],
                      "expected_tree": capture["tree"]}


def evidence(document, index, contract):
    """The evidence one run carries for one contract."""
    return document["runs"][index]["contracts"][contract]


def exact(*steps):
    return ("runs", 0, "contracts", EXACT, *steps)


def readback(*steps):
    return ("runs", 1, "contracts", READBACK, *steps)


def operation(slot, name, *steps):
    return exact("slots", slot, "operations", name, *steps)


def assignments():
    return [(slot, name) for slot in slot_receipts.SLOTS for name in slot_receipts.OPERATIONS]


def record_of(document, slot, name):
    """The evidence one operation carries."""
    return evidence(document, 0, EXACT)["slots"][slot]["operations"][name]


def windows_of(document, slot, name):
    """The windows the receipt binds, in attempt order: the correct binding's, then each row's."""
    own = record_of(document, slot, name)
    return [own["window"], *(row["window"] for row in own["refusals"])]


def observed_at(document, slot, name, substitution):
    """Where the witness's record of one attempt of one operation stands."""
    observations = record_of(document, slot, name)["observations"]
    return operation(slot, name, "observations",
                     [entry["substitution"] for entry in observations].index(substitution))


def mutated(document, path, value):
    """Copy the envelope and replace, or remove, the value at path."""
    copy = deepcopy(document)
    target = copy
    for step in path[:-1]:
        target = target[step]
    if value is REMOVE:
        del target[path[-1]]
    else:
        target[path[-1]] = value
    return copy


def reseal(document, index):
    """Bind run index to the report line it now carries, and nothing else."""
    sealed = digest(document["runs"][index]["report"])
    document["runs"][index]["report_sha256"] = sealed
    document["runs"][index]["zero_start"]["report_sha256"] = sealed
    return document


def rerun(document, index, line):
    """Replace the terminal line of run index and reseal it."""
    document = deepcopy(document)
    document["runs"][index]["report"] = line
    return reseal(document, index)


def discovered(document, index, line, root):
    """Run index becomes a discovery of root: command, report and witness of that run."""
    document = deepcopy(document)
    document["runs"][index] = run(line, document["runs"][index]["contracts"], discover=root)
    return document


def edited(document, index, **changes):
    """Change fields of one run's terminal report and reseal its digest."""
    record = json.loads(document["runs"][index]["report"])
    for key, value in changes.items():
        if value is REMOVE:
            del record[key]
        else:
            record[key] = value
    return rerun(document, index, json.dumps(record) + "\n")


def without_refusal(slot, name, substitution):
    """The envelope with one substitution removed from one operation; the window count stands."""
    document = envelope()
    rows = evidence(document, 0, EXACT)["slots"][slot]["operations"][name]["refusals"]
    rows[:] = [row for row in rows if row["substitution"] != substitution]
    return document


def without_observation(document, slot, name, substitution):
    """Remove the witness's record of one attempt; the row, the window and the window count stand."""
    observations = record_of(document, slot, name)["observations"]
    observations[:] = [entry for entry in observations if entry["substitution"] != substitution]
    return document


def refusals_of(document, slot, name):
    return evidence(document, 0, EXACT)["slots"][slot]["operations"][name]["refusals"]


def refusal_faces(document):
    """The record refusal carried on every origin and face."""
    origins = evidence(document, 1, READBACK)["origins"]
    return [entry["reply"] for origin in origins.values() for entry in origin["faces"].values()]


def readback_faces(document):
    return [entry["reply"] for entry in
            evidence(document, 1, READBACK)["readback"]["faces"].values()]


def redeliver(document):
    """Let each faithful carrier deliver the reply it now carries."""
    record = evidence(document, 1, READBACK)
    for group in [*(origin["faces"] for origin in record["origins"].values()), record["readback"]["faces"]]:
        for face, entry in group.items():
            if face != "json":
                entry["delivery"] = delivery(face, entry["reply"])
    return document


def rediagnose(document, change):
    """Rewrite the published readback record of every local face through change."""
    document = deepcopy(document)
    for entry in evidence(document, 1, READBACK)["origins"]["local"]["faces"].values():
        notes = entry["reply"]["not_verified"]
        record = json.loads(notes[1][len(slot_receipts.DIAGNOSTIC_PREFIX):])
        change(record)
        notes[1] = slot_receipts.DIAGNOSTIC_PREFIX + canonical(record)
    return redeliver(document)


def all_refusals(document, **changes):
    """Change the record refusal on every origin and face."""
    document = deepcopy(document)
    for answer in refusal_faces(document):
        answer.update(changes)
    return redeliver(document)


def all_readbacks(document, change):
    """Change the inspect reply on both faces."""
    document = deepcopy(document)
    for answer in readback_faces(document):
        change(answer)
    return redeliver(document)


def damaged(text, rng):
    """A parsed copy of the envelope text with one to three random edits."""
    document = json.loads(text)
    for _ in range(rng.randrange(1, 4)):
        container, key = document, rng.choice(sorted(document))
        for _ in range(rng.randrange(9)):
            member = container[key]
            if isinstance(member, list) and member:
                container, key = member, rng.randrange(len(member))
            elif isinstance(member, dict) and member:
                container, key = member, rng.choice(sorted(member))
            else:
                break
        value = deepcopy(rng.choice(HOSTILE))
        action = rng.randrange(6)
        if isinstance(container, dict):
            if action == 0:
                del container[key]
            elif action == 1:
                container[rng.choice(("oracles", "unit", "status", "extra", "live", "runs"))] = value
            else:
                container[key] = value
        elif action == 0:
            container.pop(key)
        elif action == 1:
            container[:] = container[:len(container) // 2]
        elif action == 2:
            container.insert(key, value)
        else:
            container[key] = value
    return document


class ReceiptCase(unittest.TestCase):
    def verify(self, document, **options):
        raw = document if type(document) in (str, bytes) else json.dumps(document)
        if "observations" not in options:
            options["observations"] = observed()["retained"]
        if "runner_captures" not in options:
            options["runner_captures"] = [fixture_capture(EXACT_MODULE), fixture_capture(READBACK_MODULE)]
        return slot_receipts.verify(raw, **options)

    def assertVerified(self, document, **options):
        verdict = self.verify(document, **options)
        self.assertEqual(verdict, {"status": "OK", "reasons": [], "findings": [],
                                   "tree": options.get("expected_tree", TREE),
                                   "contracts": [EXACT, READBACK]}, verdict)
        return verdict

    def assertVerifiedWithSyntheticSelection(self, document, *captures):
        """Exercise report mutations against a synthetic capture and its receipt windows."""
        self.assertVerified(document, observations=observe_run(document["runs"][0])["retained"],
                            runner_captures=list(captures))

    def assertRefused(self, document, *codes, **options):
        """The envelope is held, and for exactly these reasons."""
        verdict = self.verify(document, **options)
        self.assertEqual(verdict["status"], "HOLD", verdict)
        self.assertEqual(sorted(set(codes)), sorted(verdict["reasons"]), verdict)
        return verdict


class EnvelopeTests(ReceiptCase):
    """The envelope head binds the tree, the parked live route and the runs."""

    def test_positive_envelope_verifies_both_contracts(self):
        document = envelope()
        for record in document["runs"]:
            self.assertEqual(record["tree"], document["tree"])
            self.assertEqual(record["command_sha256"], digest(record["command"]))
            self.assertEqual(record["report_sha256"], digest(record["report"]))
            for name in ("run_id", "tree", "command_sha256", "report_sha256"):
                self.assertEqual(record["zero_start"][name], record[name])
        self.assertVerified(document)

    def test_one_run_can_carry_both_distinct_contracts(self):
        document = envelope()
        first, second = document["runs"]
        document["runs"] = [dict(first, contracts={EXACT: first["contracts"][EXACT],
                                                  READBACK: second["contracts"][READBACK]})]
        self.assertRefused(document, "REQUIRED_CASE_MISSING")

        capture, witness = measured_fixture(EXACT_MODULE, READBACK_MODULE)
        self.assertEqual(capture["rc"], 0)
        self.assertEqual(capture["assigned_ids"], json.loads(capture["report"])["started_ids"])
        self.assertIn(EXACT_TEST, capture["assigned_ids"])
        self.assertIn(READBACK_TEST, capture["assigned_ids"])
        contracts = {EXACT: witness["evidence"], READBACK: refusal_readback()}
        joint = recorded_run(capture, contracts, witness["control"])
        document = {**envelope_head(capture["tree"]), "runs": [joint]}
        self.assertVerified(document, runner_captures=[capture], observations=witness["windows"],
                            expected_tree=capture["tree"])

        # All envelope hashes, witnesses and required IDs agree with the joint report.
        # The independent command was still the exact-binding-only command.
        q2, q2_witness = measured_fixture(EXACT_MODULE)
        self.assertNotEqual(q2["run_id"], capture["run_id"])
        forged = rerun({**document, "runs": [recorded_run(q2, contracts, q2_witness["control"])]},
                       0, capture["report"])
        self.assertRefused(forged, "COMMAND_REPORT_SELECTION", "RUNNER_ASSIGNMENTS", "RUNNER_TERMINAL",
                           runner_captures=[q2], observations=q2_witness["windows"])

    def test_external_tree_pin_gates_joint_contract_credit(self):
        capture, witness = measured_fixture(EXACT_MODULE, READBACK_MODULE)
        tree = capture["tree"]
        self.assertNotEqual(tree, OTHER_TREE)
        contracts = {EXACT: witness["evidence"], READBACK: refusal_readback()}
        joint = recorded_run(capture, contracts, witness["control"])
        raw = json.dumps({**envelope_head(tree), "runs": [joint]})
        options = {"runner_captures": [capture], "observations": witness["windows"]}

        matching = self.assertVerified(raw, expected_tree=tree, **options)
        self.assertEqual(slot_receipts.verify(raw, **options), matching)

        foreign = self.assertRefused(raw, "TREE_MISMATCH", expected_tree=OTHER_TREE, **options)
        self.assertEqual(foreign["tree"], tree)
        self.assertEqual(foreign["contracts"], [])

    def test_same_selection_cannot_supply_windows_from_a_different_execution(self):
        capture, witness = measured_fixture(EXACT_MODULE, READBACK_MODULE)
        other, other_witness = execute_fixture(EXACT_MODULE, READBACK_MODULE)
        for field in ("tree", "argv", "rc", "report", "assigned_ids"):
            self.assertEqual(other[field], capture[field], field)
        self.assertNotEqual(other["run_id"], capture["run_id"])
        self.assertTrue(other_witness["windows"])
        joint = recorded_run(capture, {EXACT: witness["evidence"], READBACK: refusal_readback()},
                             witness["control"])
        document = {**envelope_head(capture["tree"]), "runs": [joint]}
        verdict = self.assertRefused(document, "WINDOW_FOREIGN", "WINDOW_UNOBSERVED",
                                     runner_captures=[capture], observations=other_witness["windows"])
        self.assertEqual(verdict["contracts"], [READBACK])

    def test_text_bytes_and_an_external_tree_pin(self):
        document = envelope()
        text = json.dumps(document)
        self.assertEqual(self.verify(text.encode("utf-8")), self.verify(text))
        self.assertVerified(document, expected_tree=TREE)
        self.assertRefused(document, "TREE_MISMATCH", expected_tree=OTHER_TREE)
        with self.assertRaises(ValueError):
            self.verify(document, expected_tree=OTHER_TREE.upper())
        with self.assertRaises(TypeError):
            slot_receipts.verify(document)

    def test_a_run_without_contracts_is_still_checked(self):
        document = envelope()
        module = "slot_host.adapters.rea.tests.test_adapter_gate"
        capture = fixture_capture(module)
        document["runs"].append(run(capture["report"], {}, module))
        captures = [fixture_capture(EXACT_MODULE), fixture_capture(READBACK_MODULE), capture]
        self.assertVerified(document, runner_captures=captures)
        self.assertRefused(document, "RUNNER_CAPTURE_ABSENT")
        self.assertRefused(edited(document, 2, passed=-1, expected_failures=2), "REPORT_SHAPE",
                           runner_captures=captures)
        document["runs"][2]["zero_start"] = None
        self.assertRefused(document, "START_WITNESS_ABSENT")

    def test_refuses_a_run_from_another_tree(self):
        for witness_tree, codes in ((TREE, ("TREE_MISMATCH", "START_WITNESS_FOREIGN")),
                                    (OTHER_TREE, ("TREE_MISMATCH",))):
            with self.subTest(witness_tree=witness_tree[:4]):
                document = mutated(envelope(), ("runs", 0, "tree"), OTHER_TREE)
                document["runs"][0]["zero_start"]["tree"] = witness_tree
                self.assertRefused(document, *codes)

    def test_invalid_envelope_tree_cannot_verify_either_contract_without_captures(self):
        document = mutated(envelope(), ("tree",), TREE.upper())
        verdict = self.assertRefused(document, "TREE_INVALID", runner_captures=None)
        self.assertEqual(verdict["contracts"], [])

    def test_refuses_every_declared_live_pass(self):
        receipt = "rcp_" + "a" * 32
        for path, value in (
            (("live", "promotion"), True), (("live", "live_status"), "admitted"),
            (("live", "live_admission_receipt"), receipt), (("live", "installation_status"), "installed"),
            (("live",), {"promotion": False}),
        ):
            with self.subTest(path=path):
                self.assertRefused(mutated(envelope(), path, value), "LIVE_PATH_REFUSED")
        for scope in ("live", "external_process", "production"):
            with self.subTest(scope=scope):
                self.assertRefused(mutated(envelope(), ("scope",), scope), "SCOPE")

    def test_unit_result_prose_alone_never_verifies(self):
        prose = {"unit": EXACT, "tests_cmd": "true", "files": [],
                 "oracles": {"suite": "PASS [MEASURED]"}, "negatives": {}, "notes": []}
        self.assertRefused(prose, "PROSE_ONLY")
        self.assertRefused({**prose, "schema": slot_receipts.SCHEMA}, "PROSE_ONLY")
        self.assertRefused({**envelope(), "oracles": prose["oracles"]}, "ENVELOPE_SHAPE")
        self.assertRefused({**envelope(), "runs": []}, "RUN_ABSENT", "CONTRACT_ABSENT")
        self.assertRefused(edited(envelope(), 0, status="PASS [MEASURED]"), "RUN_STATUS")
        self.assertRefused(mutated(envelope(), ("runs", 0, "rc"), "0 [MEASURED]"), "RUN_SHAPE")

    def test_envelope_head_is_strict_json_with_a_closed_shape(self):
        text = json.dumps(envelope())
        for invalid in ("[]", '"envelope"', "null", '{"schema": "x", "tree": NaN}', text + "{}",
                        text[:-1] + ', "scope": "live"}', b"\xff\xfe"):
            with self.subTest(invalid=invalid[:40]):
                self.assertRefused(invalid, "ENVELOPE_INVALID")
        self.assertRefused(mutated(envelope(), ("schema",), "rea.slot_manifest/v2"), "ENVELOPE_SCHEMA")
        self.assertRefused(mutated(envelope(), ("tree",), TREE.upper()), "TREE_INVALID")
        for path in (("tree",), ("live",), ("runs",)):
            with self.subTest(path=path):
                self.assertRefused(mutated(envelope(), path, REMOVE), "ENVELOPE_SHAPE")

    def test_requires_a_well_formed_run(self):
        self.assertRefused(mutated(envelope(), ("runs",), {}), "RUN_ABSENT", "CONTRACT_ABSENT")
        for path, value, codes in (
            (("runs", 0, "elapsed"), "1 s", ("RUN_SHAPE", "CONTRACT_ABSENT")),
            (("runs", 0, "contracts"), [], ("RUN_SHAPE", "CONTRACT_ABSENT")),
            (("runs", 0, "report"), None, ("REPORT_INVALID",)),
            (("runs", 1), [], ("RUN_SHAPE", "CONTRACT_ABSENT")),
        ):
            with self.subTest(path=path):
                self.assertRefused(mutated(envelope(), path, value), *codes)
        document = mutated(envelope(), ("runs", 0, "run_id"), "")
        document["runs"][0]["zero_start"]["run_id"] = ""
        self.assertRefused(document, "RUN_SHAPE")
        self.assertRefused(mutated(envelope(), ("runs", 0, "command"), 7), "RUN_SHAPE")


class RunReportTests(ReceiptCase):
    """The terminal run.py JSON of the bound run."""

    def test_requires_pass_and_ok(self):
        count = len(collected(EXACT_MODULE))
        for changes, codes in (
            ({"status": "FAIL"}, ("RUN_STATUS",)),
            ({"status": "HOLD"}, ("RUN_STATUS",)),
            ({"reason": "TEST_ID_MISMATCH"}, ("RUN_REASON",)),
            ({"reasons": ["UNITTEST_FAILED"]}, ("RUN_REASON",)),
            ({"unexpected_successes": 1, "passed": count - 1}, ("RUN_STATUS", "REQUIRED_CASE_NOT_PASSED")),
            ({"passed": 0}, ("RUN_COUNTS", "RUN_STATUS")),
        ):
            with self.subTest(changes=changes):
                self.assertRefused(edited(envelope(), 0, **changes), *codes)
        # run.py never selects an empty suite; an owner-pending skip there leaves nothing passed.
        self.assertRefused(rerun(envelope(), 0, report()), "REPORT_SHAPE")
        empty = {"id": BETA, "reason": "owner-pending: MAIN", "required": False}
        self.assertRefused(rerun(envelope(), 0, report(skip=(empty,))), "RUN_STATUS", "REQUIRED_CASE_MISSING",
                           "SKIPPED_REQUIRED_CASE")

    def test_requires_assigned_ids_to_equal_started_ids(self):
        ids = list(collected(EXACT_MODULE))
        forged = {"started_ids": [EXACT_TEST, ALPHA], "tests_run": 2, "passed": 2}
        self.assertRefused(edited(envelope(), 0, **forged), "TEST_ID_MISMATCH")
        self.assertRefused(edited(envelope(), 0, started_ids=[ids[1], ids[0], *ids[2:]]), "TEST_ID_MISMATCH")
        self.assertRefused(edited(envelope(), 0, **forged, missing_ids=[BETA]), "TEST_ID_MISMATCH", "MISSING_IDS")
        self.assertRefused(edited(envelope(), 0, assigned=4, assigned_ids=[EXACT_TEST, ALPHA, BETA, EXTRA],
                                  missing_ids=[EXTRA]), "TEST_ID_MISMATCH", "MISSING_IDS")
        self.assertRefused(edited(envelope(), 0, started_ids=[EXACT_TEST, ALPHA, BETA, EXTRA], tests_run=4,
                                  passed=4), "TEST_ID_MISMATCH")
        self.assertRefused(edited(envelope(), 0, started_ids=[EXACT_TEST, ALPHA, BETA, EXTRA], tests_run=4,
                                  passed=4, unexpected_ids=[EXTRA]), "TEST_ID_MISMATCH", "UNEXPECTED_IDS")

    def test_refuses_failures_and_errors(self):
        passed = len(collected(EXACT_MODULE)) - 1
        self.assertRefused(edited(envelope(), 0, failures=1, passed=passed), "FAILURES")
        self.assertRefused(edited(envelope(), 0, errors=1, passed=passed), "ERRORS")
        self.assertRefused(edited(envelope(), 1, failures=len(collected(READBACK_MODULE)), passed=0),
                           "FAILURES", "RUN_STATUS")

    def test_no_skipped_required_case(self):
        stub = {"id": BETA, "reason": "owner-pending: MAIN", "required": False}
        # run.py marks an owner-pending skip required outside discovery, whatever the row claims.
        for row in (stub, {**stub, "required": True}):
            with self.subTest(required=row["required"]):
                self.assertRefused(rerun(envelope(), 0, report(EXACT_TEST, ALPHA, skip=(row,))),
                                   "SKIPPED_REQUIRED_CASE")
        for index, case, others in ((0, EXACT_TEST, (ALPHA,)), (1, READBACK_TEST, ())):
            with self.subTest(case=case.rsplit(".", 1)[-1]):
                skipped = {"id": case, "reason": "owner-pending: MAIN", "required": False}
                codes = ("SKIPPED_REQUIRED_CASE", "REQUIRED_CASE_SKIPPED") + (() if others else ("RUN_STATUS",))
                self.assertRefused(rerun(envelope(), index, report(*others, skip=(skipped,))), *codes)
            # A discovery run does not exempt the contract's case either: it is no allowlisted live stub.
            with self.subTest(case=case.rsplit(".", 1)[-1], discover=DISCOVER_ALL):
                skipped = {"id": case, "reason": STUB_REASON, "required": False}
                codes = ("SKIPPED_REQUIRED_CASE", "REQUIRED_CASE_SKIPPED") + (() if others else ("RUN_STATUS",))
                self.assertRefused(rerun(envelope(), index, report(*others, skip=(skipped,), discover=DISCOVER_ALL)),
                                   *codes)
        # A skip for a case that never started is not an account of a skip.
        unstarted = {"id": READBACK_TEST, "reason": "fixture carrier unavailable", "required": False}
        count = len(collected(EXACT_MODULE))
        self.assertRefused(edited(envelope(), 0, skipped=1, passed=count - 1, skip_reasons=[unstarted]),
                           "SKIP_ACCOUNT")
        # Two rows for one started case would hide the outcome of another case.
        double = edited(envelope(), 0, passed=count - 2, skipped=2, skip_reasons=[{**unstarted, "id": BETA}] * 2)
        self.assertRefused(double, "SKIP_ACCOUNT")

    def test_only_a_discovery_run_may_skip_an_allowlisted_live_stub(self):
        stub = {"id": STUB, "reason": STUB_REASON, "required": False}
        self.assertEqual(slot_receipts.LIVE_STUBS[STUB], STUB_REASON)
        # The allowlisted case and its exact reason stay in the discovery denominator.
        root = "slot_host/runtime"
        discovery, _ = measured_fixture(discover=root)
        self.assertEqual(discovery["rc"], 0)
        result = json.loads(discovery["report"])
        self.assertEqual(discovery["assigned_ids"], result["started_ids"])
        self.assertIn(STUB, result["started_ids"])
        self.assertIn(stub, result["skip_reasons"])
        self.assertEqual(result["passed"], result["tests_run"] - result["skipped"])
        run = recorded_run(discovery, {}, [])
        findings = slot_receipts._Findings()
        parsed = slot_receipts._report(run["report"], run["report_sha256"], "runs[0]", findings)
        slot_receipts._runner_capture(discovery, run, parsed, 0, findings)
        self.assertEqual(findings.items, [])
        # A well-accounted extra occurrence still needs an independent assignment.
        twice = report(discover=root, skip=[*result["skip_reasons"], stub],
                       ordered=[*discovery["assigned_ids"], STUB])
        forged = {**run, "report": twice}
        parsed = slot_receipts._report(twice, digest(twice), "runs[0]", findings)
        slot_receipts._runner_capture(discovery, forged, parsed, 0, findings)
        self.assertEqual([item["code"] for item in findings.items], ["RUNNER_ASSIGNMENTS", "RUNNER_TERMINAL"])
        # A skip that is not owner-pending is never required, in either mode.
        ordinary = {"id": BETA, "reason": "fixture carrier unavailable", "required": False}
        named = fixture_capture(EXACT_MODULE, skip=(ordinary,))
        self.assertVerifiedWithSyntheticSelection(rerun(envelope(), 0, named["report"]),
                                                  named, fixture_capture(READBACK_MODULE))
        root = "slot_host/adapters/rea/tests"
        discovery = fixture_capture(discover=root, skip=(ordinary,))
        self.assertVerifiedWithSyntheticSelection(discovered(envelope(), 0, discovery["report"], root),
                                                  discovery, fixture_capture(READBACK_MODULE))
        for label, row, discover, code in (
            ("named modules", stub, None, "SKIPPED_REQUIRED_CASE"),
            ("another owner's reason", {**stub, "reason": "owner-pending: T05"}, DISCOVER_ALL,
             "SKIPPED_REQUIRED_CASE"),
            ("the MAIN owner's reason", {**stub, "reason": "owner-pending: MAIN"}, DISCOVER_ALL,
             "SKIPPED_REQUIRED_CASE"),
            ("reason case", {**stub, "reason": "Owner-Pending: T01"}, DISCOVER_ALL, "SKIPPED_REQUIRED_CASE"),
            ("reason spacing", {**stub, "reason": "owner-pending:T01"}, DISCOVER_ALL, "SKIPPED_REQUIRED_CASE"),
            ("unlisted case", {**stub, "id": BETA}, DISCOVER_ALL, "SKIPPED_REQUIRED_CASE"),
            ("another allowlisted case", {**stub, "id": STUB_CASE + ".test_live_attempt_recovery_owner_pending"},
             DISCOVER_ALL, "SKIPPED_REQUIRED_CASE"),
            ("claimed required", {**stub, "required": True}, DISCOVER_ALL, "SKIP_REQUIRED_MISMATCH"),
            ("ordinary skip claimed required", {**ordinary, "required": True}, None, "SKIP_REQUIRED_MISMATCH"),
        ):
            with self.subTest(case=label):
                self.assertRefused(rerun(envelope(), 0, report(EXACT_TEST, ALPHA, skip=(row,), discover=discover)),
                                   code)

    def test_report_names_one_selection_the_runner_admits(self):
        document, options = measured_discovery()
        root = "slot_host/adapters/rea/tests"
        self.assertVerified(document, **options)
        self.assertRefused(edited(document, 0, modules=[EXACT_MODULE]), "REPORT_SHAPE", **options)
        for label, document, codes in (
            ("root outside the five", rerun(envelope(), 0, report(EXACT_TEST, ALPHA, discover="slot_host/adapters")),
             ("REPORT_SHAPE",)),
            ("named modules without one", edited(envelope(), 0, modules=[]), ("REPORT_SHAPE",)),
            ("module the runner refuses", edited(envelope(), 0, modules=["slot_host"]), ("REPORT_SHAPE",)),
            ("another module's cases", edited(envelope(), 0, modules=[READBACK_MODULE]), ("REPORT_SHAPE",)),
            ("case outside the root", rerun(envelope(), 0, report(EXACT_TEST, ALPHA, discover="slot_host/runtime")),
             ("REPORT_SHAPE",)),
            # The stub cannot be discovered under the root that holds the exact-binding case.
            ("stub outside the root",
             rerun(envelope(), 0, report(EXACT_TEST, skip=({"id": STUB, "reason": STUB_REASON, "required": False},),
                                          discover=root)), ("REPORT_SHAPE",)),
            # Discovery starts test_*.py modules only, under "." as well.
            ("case outside any test module",
             rerun(envelope(), 0, report(EXACT_TEST, "slot_host.runtime.owner_handoff.U12Handoff.test_live",
                                          discover=DISCOVER_ALL)), ("REPORT_SHAPE",)),
            ("class without a module",
             rerun(envelope(), 0, report(EXACT_TEST, "U12Handoff.test_live", discover=DISCOVER_ALL)),
             ("REPORT_SHAPE",)),
            ("integer modules", edited(envelope(), 0, modules=7), ("REPORT_SHAPE",)),
        ):
            with self.subTest(case=label):
                self.assertRefused(document, *codes)

    def test_count_and_type_fields_are_exact(self):
        count = len(collected(EXACT_MODULE))
        for changes, codes in (
            ({"assigned": count + 1}, ("RUN_COUNTS",)),
            ({"passed": count - 1}, ("RUN_COUNTS",)),
            ({"skipped": 1}, ("RUN_COUNTS",)),
            ({"tests_run": 2}, ("RUN_COUNTS",)),
            ({"tests_run": True}, ("REPORT_SHAPE",)),
            ({"passed": "3"}, ("REPORT_SHAPE",)),
            # No count is negative, float or boolean, whatever the totals say.
            ({"passed": -1}, ("REPORT_SHAPE",)),
            ({"passed": -1, "expected_failures": 4}, ("REPORT_SHAPE",)),
            ({"assigned": -3}, ("REPORT_SHAPE",)),
            ({"tests_run": -3}, ("REPORT_SHAPE",)),
            ({"skipped": -1}, ("REPORT_SHAPE",)),
            ({"errors": -1}, ("REPORT_SHAPE",)),
            ({"failures": -1}, ("REPORT_SHAPE",)),
            ({"expected_failures": 1.0}, ("REPORT_SHAPE",)),
            ({"unexpected_successes": -1}, ("REPORT_SHAPE",)),
            ({"passed": 3.0}, ("REPORT_SHAPE",)),
            ({"discover": 7}, ("REPORT_SHAPE",)),
            ({"modules": EXACT_MODULE}, ("REPORT_SHAPE",)),
            ({"assigned_ids": REMOVE}, ("REPORT_SHAPE",)),
            ({"elapsed": "1 s"}, ("REPORT_SHAPE",)),
            ({"skip_reasons": [{"id": BETA, "reason": "owner-pending: MAIN"}]}, ("REPORT_SHAPE",)),
            ({"skip_reasons": [{"id": BETA, "required": False}]}, ("REPORT_SHAPE",)),
            ({"missing_ids": [7]}, ("REPORT_SHAPE",)),
        ):
            with self.subTest(changes=changes):
                self.assertRefused(edited(envelope(), 0, **changes), *codes)

    def test_report_bytes_and_digest_are_bound(self):
        # Content changed under the former digest.
        document = envelope()
        record = json.loads(document["runs"][0]["report"])
        record["modules"].append(STUB_MODULE)
        document["runs"][0]["report"] = json.dumps(record) + "\n"
        self.assertRefused(document, "REPORT_DIGEST_MISMATCH")
        # Resealed, but not the bytes run.py prints.
        compact = json.dumps(json.loads(envelope()["runs"][0]["report"]), separators=(",", ":")) + "\n"
        self.assertRefused(rerun(envelope(), 0, compact), "REPORT_BYTES")
        line = envelope()["runs"][0]["report"]
        for invalid, code in ((line + "{}", "REPORT_INVALID"), ("", "REPORT_INVALID"),
                              (line.replace(f'"passed": {len(collected(EXACT_MODULE))}', '"passed": NaN'),
                               "REPORT_INVALID"),
                              (line[:-2] + ', "status": "FAIL"}\n', "REPORT_INVALID"),
                              ("[1]\n", "REPORT_SHAPE")):
            with self.subTest(invalid=invalid[:50]):
                self.assertRefused(rerun(envelope(), 0, invalid), code)

    def test_terminal_line_must_be_a_run_report(self):
        hold = json.dumps({"status": "HOLD", "reason": slot_receipts.PARKED,
                           "missing": {"MAIN enrolment": "AUSENTE"}}) + "\n"
        self.assertRefused(rerun(mutated(envelope(), ("runs", 0, "rc"), 3), 0, hold),
                           "RUN_RC", "REPORT_HOLD")
        child = json.dumps({"status": "FAIL", "reason": "FIXTURE_CHILD_EXIT", "returncode": 2, "discover": None,
                            "modules": []}) + "\n"
        self.assertRefused(rerun(envelope(), 0, child), "REPORT_SHAPE")

    def test_run_exit_code_and_command_digest(self):
        self.assertRefused(mutated(envelope(), ("runs", 0, "rc"), 1), "RUN_RC")
        self.assertRefused(mutated(envelope(), ("runs", 1, "rc"), 3), "RUN_RC")
        self.assertRefused(mutated(envelope(), ("runs", 0, "rc"), False), "RUN_SHAPE")
        self.assertRefused(mutated(envelope(), ("runs", 0, "command"), "synthetic run.py another.module"),
                           "COMMAND_DIGEST_MISMATCH")
        self.assertRefused(mutated(envelope(), ("runs", 0, "command_sha256"), "0" * 64),
                           "COMMAND_DIGEST_MISMATCH", "START_WITNESS_FOREIGN")


class RunnerCaptureTests(ReceiptCase):
    def test_substituted_discovery_root_refuses_after_rehash(self):
        document, options = measured_discovery()
        self.assertVerified(document, **options)
        # "." contains every case in the narrower run. Report-only scoping cannot distinguish it.
        forged = edited(document, 0, discover=DISCOVER_ALL)
        self.assertRefused(forged, "COMMAND_REPORT_SELECTION", "RUNNER_TERMINAL", **options)

    def test_omitted_assignment_refuses_after_balancing_the_report(self):
        document, options = measured_discovery()
        capture = options["runner_captures"][0]
        self.assertIn(ALPHA, capture["assigned_ids"])
        ids = [case for case in capture["assigned_ids"] if case != ALPHA]
        count = len(ids)
        result = json.loads(capture["report"])
        self.assertNotIn(ALPHA, [skip["id"] for skip in result["skip_reasons"]])
        forged = edited(document, 0, assigned_ids=ids, started_ids=ids, assigned=count,
                        tests_run=count, passed=result["passed"] - 1)
        self.assertRefused(forged, "RUNNER_ASSIGNMENTS", "RUNNER_TERMINAL", **options)

    def test_synthetic_and_noncanonical_argv_refuse_even_when_bound(self):
        capture = fixture_capture(EXACT_MODULE)
        for argv in (
            ["synthetic", "run.py", EXACT_MODULE],
            ["python3", "-IB", "run.py", "--workspace", WORKSPACE, EXACT_MODULE],
            ["python3", "-IB", RUNNER, EXACT_MODULE],
            runner_argv(discover="slot_host/adapters/rea/tests/."),
            [*runner_argv(EXACT_MODULE), "--discover", DISCOVER_ALL],
        ):
            with self.subTest(argv=argv):
                document = envelope()
                record = document["runs"][0]
                record["command"] = " ".join(argv)
                record["command_sha256"] = digest(record["command"])
                record["zero_start"]["command_sha256"] = record["command_sha256"]
                captures = [{**capture, "argv": argv}, fixture_capture(READBACK_MODULE)]
                self.assertRefused(document, "RUNNER_ARGV", runner_captures=captures,
                                   observations=observe_run(record)["retained"])

    def test_foreign_or_unretained_runner_record_refuses(self):
        document = envelope()
        first, second = fixture_capture(EXACT_MODULE), fixture_capture(READBACK_MODULE)
        for replacement, reasons in (
            ([{**first, "tree": OTHER_TREE}], ("RUNNER_CAPTURE_BINDING",)),
            ([{**first, "run_id": "different-run"}], ("RUNNER_CAPTURE_ABSENT",)),
            ([{**first, "rc": 1}], ("RUNNER_CAPTURE_BINDING",)),
            ([{**first, "rc": False}], ("RUNNER_CAPTURE_SHAPE", "RUNNER_CAPTURE_ABSENT")),
            ([first, first], ("RUNNER_CAPTURE_REPEATED", "RUNNER_CAPTURE_ABSENT")),
            ([], ("RUNNER_CAPTURE_ABSENT",)),
        ):
            with self.subTest(reasons=reasons):
                self.assertRefused(document, *reasons, runner_captures=[*replacement, second])

    def test_changed_skip_reason_refuses_even_when_the_skip_is_optional(self):
        original = {"id": BETA, "reason": "fixture carrier unavailable", "required": False}
        capture = fixture_capture(EXACT_MODULE, skip=(original,))
        document = rerun(envelope(), 0, capture["report"])
        captures = [capture, fixture_capture(READBACK_MODULE)]
        self.assertVerifiedWithSyntheticSelection(document, *captures)
        forged = edited(document, 0, skip_reasons=[{**original, "reason": "different reason"}])
        self.assertRefused(forged, "RUNNER_TERMINAL", runner_captures=captures,
                           observations=observe_run(forged["runs"][0])["retained"])


class StartWitnessTests(ReceiptCase):
    """The zero-start witness of the same run."""

    def test_refuses_an_absent_or_foreign_start_witness(self):
        for index in (0, 1):
            with self.subTest(run=index):
                self.assertRefused(mutated(envelope(), ("runs", index, "zero_start"), None),
                                   "START_WITNESS_ABSENT")
        self.assertRefused(mutated(envelope(), ("runs", 0, "zero_start"), REMOVE), "RUN_SHAPE", "CONTRACT_ABSENT")
        self.assertRefused(mutated(envelope(), ("runs", 0, "zero_start"), envelope()["runs"][1]["zero_start"]),
                           "START_WITNESS_FOREIGN")
        for name, value in (("run_id", "run-other"), ("tree", OTHER_TREE), ("command_sha256", "0" * 64),
                            ("report_sha256", "1" * 64)):
            with self.subTest(name=name):
                self.assertRefused(mutated(envelope(), ("runs", 0, "zero_start", name), value),
                                   "START_WITNESS_FOREIGN")

    def test_requires_zero_starts_no_effect_and_a_proven_witness(self):
        for name, value, code in (
            ("process_starts", 1, "PROCESS_STARTS"), ("process_starts", True, "PROCESS_STARTS"),
            ("process_starts", None, "PROCESS_STARTS"),
            ("events", ["os.exec"], "LAUNCH_EVENTS"), ("events", "", "LAUNCH_EVENTS"),
            ("effect_dispatches", 1, "EFFECT_DISPATCHES"), ("effect_dispatches", False, "EFFECT_DISPATCHES"),
            ("control", [], "WITNESS_UNPROVEN"), ("control", ["subprocess.Popen"], "WITNESS_UNPROVEN"),
            ("control", "os.exec", "WITNESS_UNPROVEN"),
        ):
            with self.subTest(name=name, value=value):
                self.assertRefused(mutated(envelope(), ("runs", 0, "zero_start", name), value), code)
        for path, value in ((("process_starts",), REMOVE), (("windows",), 1)):
            with self.subTest(path=path):
                self.assertRefused(mutated(envelope(), ("runs", 0, "zero_start", *path), value),
                                   "START_WITNESS_SHAPE")


class ContractBindingTests(ReceiptCase):
    """Each contract names its own case in the run that carries it."""

    def test_refuses_a_missing_ambiguous_or_unknown_contract(self):
        for index, contract in ((0, EXACT), (1, READBACK)):
            with self.subTest(contract=contract):
                self.assertRefused(mutated(envelope(), ("runs", index, "contracts"), {}), "CONTRACT_ABSENT")
        both = {READBACK: evidence(envelope(), 1, READBACK), EXACT: evidence(envelope(), 0, EXACT)}
        self.assertRefused(mutated(envelope(), ("runs", 1, "contracts"), both), "CONTRACT_AMBIGUOUS")
        self.assertRefused(mutated(envelope(), ("runs", 0, "contracts"), {"SLOT_FOO": {}}),
                           "CONTRACT_UNKNOWN", "CONTRACT_ABSENT")
        for prose in ("PASS [MEASURED]", {"status": "PASS", "oracles": {}}):
            with self.subTest(prose=prose):
                self.assertRefused(mutated(envelope(), ("runs", 1, "contracts"), {READBACK: prose}),
                                   "CONTRACT_SHAPE")

    def test_refuses_a_missing_required_case(self):
        self.assertRefused(rerun(envelope(), 0, report(ALPHA, BETA)), "REQUIRED_CASE_MISSING")
        # An empty selection is not a run run.py reports.
        self.assertRefused(rerun(envelope(), 1, report()), "REPORT_SHAPE")
        # The exact-binding evidence bound to the refusal module's run names a case that run never started.
        swapped = mutated(envelope(), ("runs", 0, "contracts"), {})
        swapped["runs"][1]["contracts"] = {EXACT: evidence(envelope(), 0, EXACT)}
        self.assertRefused(swapped, "CONTRACT_ABSENT", "REQUIRED_CASE_MISSING")
        # A case that ran without passing never stands for the contract.
        self.assertRefused(edited(envelope(), 0, expected_failures=1, passed=len(collected(EXACT_MODULE)) - 1),
                           "REQUIRED_CASE_NOT_PASSED")


class ExactBindingTests(ReceiptCase):
    """SLOT_EXACT_BINDING_B2: every manifest operation reaches MAIN parked and refuses substitutions."""

    def test_every_operation_reaches_the_parked_main_gate_and_starts_nothing(self):
        document = envelope()
        slots = evidence(document, 0, EXACT)["slots"]
        windows = 0
        for slot, name in assignments():
            with self.subTest(slot=slot, operation=name):
                record = slots[slot]
                self.assertEqual((record["transport"], record["framing"], record["status"]),
                                 (slot_receipts.SLOTS[slot]["transport"], slot_receipts.SLOTS[slot]["framing"],
                                  "not_installed"))
                carried = record["operations"][name]
                self.assertEqual(carried["route"], f"ext.{slot}.{name}")
                parked = carried["parked"]
                self.assertEqual((parked["reason"], parked["stages"]),
                                 ("production_gates_absent", ["readback", "main", "launch"]))
                self.assertEqual(parked["main_enrolment"], {
                    "slot_id": slot, "adapter_id": slot_receipts.SLOTS[slot]["adapter_id"],
                    "operation_id": name, "transport": slot_receipts.SLOTS[slot]["transport"],
                    "status": "AUSENTE", "reason": "main_not_enrolled: owner-pending: MAIN"})
                self.assertEqual(set(parked["live_gates"].values()), {"AUSENTE"})
                # Every operation refuses eight substitutions, and each names its own window.
                self.assertEqual([row["substitution"] for row in carried["refusals"]], attempts_of(slot, name))
                self.assertEqual(len(carried["refusals"]), 8)
                # The correct binding's window and one per substitution: each is one witness record.
                self.assertEqual(carried["window"]["substitution"], CORRECT)
                self.assertEqual([entry["substitution"] for entry in carried["observations"]],
                                 [CORRECT, *attempts_of(slot, name)])
                self.assertEqual(carried["starts"], {"windows": 9, "events": [], "effect_dispatches": 0})
                windows += carried["starts"]["windows"]
        # Nine correct bindings and seventy-two substitutions, one measured window each.
        self.assertEqual(windows, 81)
        self.assertVerified(document)

    def test_refuses_a_transport_swap_on_any_slot(self):
        for slot, declared in slot_receipts.SLOTS.items():
            for name, value in (("transport", declared["alternate"]),
                                ("framing", "jsonrpc_stdio" if declared["framing"] == "none" else "none")):
                with self.subTest(slot=slot, name=name):
                    self.assertRefused(mutated(envelope(), exact("slots", slot, name), value), "TRANSPORT_SWAP")

    def test_every_slot_covers_record_replay_and_compare(self):
        for slot, name in assignments():
            with self.subTest(slot=slot, removed=name):
                self.assertRefused(mutated(envelope(), operation(slot, name), REMOVE), "OPERATION_MISSING")
        operations = evidence(envelope(), 0, EXACT)["slots"]
        for slot, name in assignments():
            other = "replay" if name != "replay" else "compare"
            for steps, value in ((("binding",), deepcopy(operations[slot]["operations"][other]["binding"])),
                                 (("route",), f"ext.{slot}.{other}")):
                with self.subTest(slot=slot, operation=name, steps=steps):
                    self.assertRefused(mutated(envelope(), operation(slot, name, *steps), value), "BINDING_MISMATCH")
        extra = deepcopy(operations["rea"]["operations"]["compare"])
        self.assertRefused(mutated(envelope(), operation("rea", "conform"), extra), "OPERATION_UNEXPECTED")

    def test_binding_is_compared_as_json(self):
        # Python equality calls False == 0; the manifest's position is the integer 0.
        at = operation("rust-anything", "record", "binding", "typed_args", 0, "position")
        for value in (False, True, 0.0, "0", None, 1):
            with self.subTest(position=value):
                self.assertRefused(mutated(envelope(), at, value), "BINDING_MISMATCH")
        for slot, name in assignments():
            binding = slot_receipts.BINDINGS[slot, name]
            for key, leaf in binding.items():
                # A null is neither false nor 0 nor empty; a list is not an object.
                for value in ((False, 0, "") if leaf is None else (dict(enumerate(leaf)),) if type(leaf) is list else ()):
                    with self.subTest(slot=slot, operation=name, member=key, value=value):
                        self.assertRefused(mutated(envelope(), operation(slot, name, "binding", key), value),
                                           "BINDING_MISMATCH")
            # The key order of a JSON object is not part of the binding.
            reordered = {key: dict(reversed(list(binding[key].items()))) if type(binding[key]) is dict
                         else binding[key] for key in reversed(list(binding))}
            with self.subTest(slot=slot, operation=name, case="key order"):
                self.assertVerified(mutated(envelope(), operation(slot, name, "binding"), reordered))

    def test_refuses_a_missing_substituted_or_live_slot(self):
        slots = evidence(envelope(), 0, EXACT)["slots"]
        self.assertRefused(mutated(envelope(), exact("slots", "rea"), REMOVE), "SLOT_MISSING")
        self.assertRefused(mutated(envelope(), exact("slots", "fixture-slot"), slots["rea"]), "SLOT_UNEXPECTED")
        for name, value, code in (("adapter_id", "fixture.v1", "BINDING_MISMATCH"),
                                  ("status", "registered", "SLOT_STATUS")):
            with self.subTest(name=name):
                self.assertRefused(mutated(envelope(), exact("slots", "rea", name), value), code)

    def test_correct_binding_reaches_the_parked_main_gate(self):
        receipt = "rcp_" + "a" * 32
        for slot, name in assignments():
            for steps, value, code in (
                (("reason",), "profile_not_admitted", "PARKED_GATE"),
                (("promotion",), True, "PARKED_GATE"),
                (("live_status",), "admitted", "PARKED_GATE"),
                (("live_admission_receipt",), receipt, "PARKED_GATE"),
                (("installation_status",), "installed", "PARKED_GATE"),
                (("stages",), ["main", "readback", "launch"], "MAIN_GATE"),
                (("stages",), ["readback", "main"], "MAIN_GATE"),
                (("stages",), [], "MAIN_GATE"),
                (("main_enrolment", "status"), "PASS", "MAIN_EVIDENCE"),
                (("main_enrolment", "status"), REMOVE, "MAIN_EVIDENCE"),
                (("main_enrolment", "reason"), "main_not_enrolled", "MAIN_EVIDENCE"),
                (("main_enrolment", "reason"), "main_not_enrolled: owner-pending: main", "MAIN_EVIDENCE"),
                (("main_enrolment", "slot_id"), "other-slot", "MAIN_EVIDENCE"),
                (("main_enrolment", "adapter_id"), "fixture.v1", "MAIN_EVIDENCE"),
                (("main_enrolment", "operation_id"), "other-operation", "MAIN_EVIDENCE"),
                (("main_enrolment", "transport"), "cli_subcommand", "MAIN_EVIDENCE"),
                (("live_gates", "MAIN enrolment"), "PASS", "LIVE_GATE"),
                (("live_gates",), {}, "LIVE_GATE_COVERAGE"),
                (("live_gates",), [], "LIVE_GATE_COVERAGE"),
            ):
                with self.subTest(slot=slot, operation=name, steps=steps, value=value):
                    self.assertRefused(mutated(envelope(), operation(slot, name, "parked", *steps), value), code)

    def test_live_gates_are_exactly_the_ten_admission_emits(self):
        self.assertEqual(slot_receipts.LIVE_GATES, LIVE_GATES)
        self.assertEqual(len(set(LIVE_GATES)), 10)
        for slot, name in assignments():
            here = operation(slot, name, "parked", "live_gates")
            cases = (
                *(("one gate removed: " + gate, gates_without(gate), "LIVE_GATE_COVERAGE") for gate in LIVE_GATES),
                *(("gate renamed: " + gate, gates_renamed(gate), "LIVE_GATE_COVERAGE") for gate in LIVE_GATES),
                ("every gate replaced by one unrelated name", {"unrelated": "AUSENTE"}, "LIVE_GATE_COVERAGE"),
                ("MAIN enrolment renamed, value kept",
                 {**gates_without("MAIN enrolment"), "MAIN enrollment": "AUSENTE"}, "LIVE_GATE_COVERAGE"),
                ("one extra gate", {**dict.fromkeys(LIVE_GATES, "AUSENTE"), "extra gate": "AUSENTE"},
                 "LIVE_GATE_COVERAGE"),
                ("the gates as a list", [{"name": gate, "status": "AUSENTE"} for gate in LIVE_GATES],
                 "LIVE_GATE_COVERAGE"),
            )
            for label, value, code in cases:
                with self.subTest(slot=slot, operation=name, case=label):
                    self.assertRefused(mutated(envelope(), here, value), code)
            # Under the exact names, only the AUSENTE value passes.
            for gate in LIVE_GATES:
                with self.subTest(slot=slot, operation=name, gate=gate):
                    self.assertRefused(mutated(envelope(), (*here, gate), "PASS"), "LIVE_GATE")

    def test_wrong_identities_refuse_before_main(self):
        for slot, name in assignments():
            for substitution in attempts_of(slot, name):
                with self.subTest(slot=slot, operation=name, removed=substitution):
                    # No row stands for its window, so its observation is left unused.
                    self.assertRefused(without_refusal(slot, name, substitution), "REFUSAL_MISSING", *ORPHAN)
        rows = refusals_of(envelope(), "rea", "compare")
        index = attempts_of("rea", "compare").index("inspector")
        at = operation("rea", "compare", "refusals", index)
        self.assertRefused(mutated(envelope(), operation("rea", "compare", "refusals"), [*rows, rows[index]]),
                           "REFUSAL_UNEXPECTED", *ORPHAN)
        # A row is its substitution only under that substitution's reason, and the reverse.
        stranger = ("REFUSAL_MISSING", "REFUSAL_UNEXPECTED", *ORPHAN)
        for steps, value in ((("reason",), "profile_not_admitted"), (("reason",), "production_gates_absent"),
                             (("substitution",), "transport"), (("substitution",), "fixture.v1"),
                             (("substitution",), ["inspector"]), (("substitution",), REMOVE)):
            with self.subTest(path=steps, value=value):
                self.assertRefused(mutated(envelope(), (*at, *steps), value), *stranger)
        # MAIN evidence on a refusal is an undeclared key. Its row is not read, so its witness record is unused.
        self.assertRefused(mutated(envelope(), at, {**rows[index], "main_enrolment": {}}), "CONTRACT_SHAPE", *ORPHAN)
        for name, value, code in (("promotion", True, "PARKED_GATE"),
                                  ("installation_status", "installed", "PARKED_GATE"),
                                  ("live_admission_receipt", "rcp_" + "b" * 32, "PARKED_GATE")):
            with self.subTest(name=name):
                self.assertRefused(mutated(envelope(), at, {**rows[index], **{name: value}}), code)

    def test_refusal_wire_and_stale_status_are_exact(self):
        # operation_transport_not_declared is first and receipt_stale fifth for every operation.
        swap, stale = 0, 4
        for slot, name in assignments():
            base = operation(slot, name, "refusals")
            for position, field, value, code in (
                (swap, "transport_reached", True, "CARRIER_MISMATCH"),
                (swap, "wire", slot_receipts.SLOTS[slot]["transport"], "TRANSPORT_SWAP"),
                (stale + 1, "transport_reached", False, "CARRIER_MISMATCH"),
                (stale, "status", None, "PARKED_GATE"),
            ):
                with self.subTest(slot=slot, operation=name, field=field, value=value):
                    self.assertRefused(mutated(envelope(), (*base, position, field), value), code)
            document = mutated(envelope(), (*base, stale, "rc"), None)
            self.assertRefused(document, "PARKED_GATE")
        # The invalid typed argv belongs to the cli_subcommand operation only.
        for slot, name in assignments():
            if slot_receipts.BINDINGS[slot, name]["kind"] == "cli_subcommand":
                continue
            with self.subTest(slot=slot, operation=name, case="invalid carrier"):
                self.assertRefused(mutated(envelope(), operation(slot, name, "refusals"),
                                           [*refusals_of(envelope(), slot, name),
                                            row_of("carrier.argv")]), "REFUSAL_UNEXPECTED")
        self.assertRefused(without_refusal("rust-anything", "record", "carrier.argv"), "REFUSAL_MISSING", *ORPHAN)

    def test_starts_stay_zero_for_every_operation(self):
        for slot, name in assignments():
            for field, value in (("events", ["os.exec"]), ("effect_dispatches", 1), ("windows", 1),
                                 ("windows", True)):
                with self.subTest(slot=slot, operation=name, field=field, value=value):
                    self.assertRefused(mutated(envelope(), operation(slot, name, "starts", field), value),
                                       "STARTS_NOT_ZERO")


class AttemptWindowTests(ReceiptCase):
    """SLOT_ATTEMPT_WINDOW_B4: each attempt of an operation is one window the witness observed for it alone."""

    def test_the_receipt_is_the_accepted_case_s_observed_round_trips(self):
        seen = observed()
        # This module's witness saw the os.exec attempt of its own control.
        self.assertEqual(seen["control"], ["os.exec"])
        rounds = seen["rounds"]
        document = envelope()
        # Nine round trips for each of the nine operations.
        self.assertEqual(len(rounds), 81)
        for slot, name in assignments():
            with self.subTest(slot=slot, operation=name):
                own = [trip for trip in rounds if (trip["slot"], trip["operation"]) == (slot, name)]
                carried = record_of(document, slot, name)
                self.assertEqual([trip["result"]["reason"] for trip in own],
                                 [CORRECT, *(row["reason"] for row in carried["refusals"])])
                self.assertEqual([trip["events"] for trip in own], [[]] * 9)
                self.assertEqual([trip["effect_dispatches"] for trip in own], [0] * 9)
                for trip, bound in zip(own, windows_of(document, slot, name)):
                    # Each window carries the wire of its round trip and what the witness measured in it.
                    self.assertEqual((bound["wire"], bound["events"], bound["effect_dispatches"]),
                                     (trip["wire"], trip["events"], trip["effect_dispatches"]))
                    self.assertEqual(bound["adapter_id"], trip["inputs"]["binding"].adapter_id)
                    # Its carrier is what the gate asked its transport to carry.
                    for ask in trip["asked"]:
                        self.assertEqual(bound["carrier"], framed(ask[3]))
                # The correct binding reaches readback, MAIN and launch in that order. Of the substitutions,
                # only the retained readback reaches readback; none reaches MAIN.
                self.assertEqual(own[0]["stages"], ["readback", "main", "launch"])
                self.assertEqual([trip["stages"] for trip in own[1:]], [[]] * 5 + [["readback"], [], []])
                self.assertEqual(carried["parked"]["stages"], own[0]["stages"])
                self.assertEqual(carried["observations"], windows_of(document, slot, name))
        self.assertVerified(document)

    def test_all_retained_round_trips_are_consumed_once(self):
        document = envelope()
        retained = observed()["retained"]
        windows = {(window["route"], window["substitution"]): window
                   for slot, name in assignments() for window in windows_of(document, slot, name)}
        self.assertEqual(len(retained), 81)
        self.assertEqual(len(windows), 81)
        run = document["runs"][0]
        for record in retained:
            actual = record["window"]
            self.assertEqual(actual, windows.pop((actual["route"], actual["substitution"])))
            for name in ("tree", "run_id", "command_sha256", "report_sha256"):
                self.assertEqual(record[name], run[name])
            self.assertEqual((actual["events"], actual["effect_dispatches"]), ([], 0))
        self.assertFalse(windows)
        self.assertVerified(document, observations=list(reversed(retained)))
        self.assertRefused(document, "WINDOW_REPLAYED", observations=[*retained, deepcopy(retained[-1])])

    def test_copy_in_the_envelope_cannot_replace_a_retained_carrier_refusal(self):
        document = envelope()
        retained = observed()["retained"]
        for slot, operation in (("rea", "record"), ("craft-anything", "replay")):
            route = f"ext.{slot}.{operation}"
            pair = SHARED[slot, operation]
            carried = record_of(document, slot, operation)
            for missing, surviving in (pair, pair[::-1]):
                with self.subTest(route=route, substitution=missing):
                    row_index, refusal = next((index, row) for index, row in enumerate(carried["refusals"])
                                              if row["substitution"] == missing)
                    self.assertEqual(refusal["reason"], "fixture_carrier_mismatch")
                    copied = next(window for window in carried["observations"] if window["substitution"] == missing)
                    self.assertEqual(refusal["window"], copied)
                    genuine = next(record for record in retained if record["window"] == copied)
                    other = next(record for record in retained if (record["window"]["route"],
                                                                   record["window"]["substitution"])
                                 == (route, surviving))
                    withheld = [record for record in retained if record is not genuine]
                    at = f"runs[0].contracts.{EXACT}.slots.{slot}.operations.{operation}.refusals[{row_index}].window"
                    verdict = self.assertRefused(document, "WINDOW_UNOBSERVED", observations=withheld)
                    self.assertEqual(verdict["findings"], [{"code": "WINDOW_UNOBSERVED", "path": at}])
                    self.assertEqual(verdict["contracts"], [READBACK])
                    self.assertRefused(document, "WINDOW_REPLAYED", "WINDOW_UNOBSERVED",
                                       observations=[*withheld, deepcopy(other)])
                    self.assertVerified(document, observations=[*withheld, genuine])
                    self.assertEqual((genuine["window"]["events"], genuine["window"]["effect_dispatches"]), ([], 0))

    def test_retained_record_binds_tree_run_operation_substitution_and_window(self):
        document = envelope()
        retained = observed()["retained"]
        record = next(entry for entry in retained if (entry["window"]["route"], entry["window"]["substitution"])
                      == ("ext.rea.record", "carrier.framing"))
        other_records = [entry for entry in retained if entry is not record]
        for field, value in (("tree", OTHER_TREE), ("run_id", "run-foreign"),
                             ("command_sha256", "0" * 64), ("report_sha256", "0" * 64)):
            with self.subTest(field=field):
                self.assertRefused(document, "WINDOW_FOREIGN", "WINDOW_UNOBSERVED",
                                   observations=[*other_records, dict(record, **{field: value})])
        for field, value in (("route", "ext.rea.compare"), ("substitution", "carrier.tool"),
                             ("carrier", "other carrier"), ("adverse", {}),
                             ("events", ["os.exec"]), ("effect_dispatches", False), ("effect_dispatches", 1)):
            with self.subTest(field=field, value=value):
                wrong_window = dict(record["window"], **{field: value})
                self.assertRefused(document, "WINDOW_BINDING", "WINDOW_UNOBSERVED",
                                   observations=[*other_records, dict(record, window=wrong_window)])

    def test_missing_retained_records_preserve_shape_precedence(self):
        document = envelope()
        verdict = self.verify(document, observations=None)
        self.assertEqual((verdict["status"], verdict["reasons"], verdict["contracts"]),
                         ("HOLD", ["WINDOW_UNOBSERVED"], [READBACK]))
        self.assertEqual(len(verdict["findings"]), 81)
        self.assertRefused(document, "WINDOW_UNOBSERVED", observations=[])
        self.assertRefused(document, "WINDOW_SHAPE", "WINDOW_UNOBSERVED", observations={})
        for malformed, reason in (
            ({"unit": "SLOT_INDEPENDENT_WINDOWS_B5", "oracles": {}}, "PROSE_ONLY"),
            ({"schema": slot_receipts.SCHEMA}, "ENVELOPE_SHAPE"),
            (mutated(document, operation("rea", "record", "observations"), REMOVE), "CONTRACT_SHAPE"),
        ):
            with self.subTest(reason=reason):
                self.assertRefused(malformed, reason, observations={})
        verdict = self.verify(mutated(document, readback("starts"), REMOVE), observations=None)
        self.assertEqual(verdict["reasons"], ["CONTRACT_SHAPE", "WINDOW_UNOBSERVED"])

    def test_the_zeroes_are_what_the_witness_measured(self):
        # The receipt carries each measurement as it was seen. A round trip seen starting a process, or
        # dispatching an effect, is a window that does not stand.
        base = observed()["rounds"]
        at = f"runs[0].contracts.{EXACT}.slots.rust-anything.operations.record.refusals[6].window"
        for field, value in (("events", ["os.exec"]), ("effect_dispatches", 1)):
            with self.subTest(field=field):
                rounds = [dict(trip) for trip in base]
                # rust-anything.record, carrier.subcommand: the seventh round trip of the first operation.
                rounds[7][field] = value
                row = record_of(envelope(rounds), "rust-anything", "record")["refusals"][6]
                self.assertEqual(row["window"][field], value)
                verdict = self.assertRefused(envelope(rounds), "STARTS_NOT_ZERO", *ORPHAN)
                self.assertIn({"code": "STARTS_NOT_ZERO", "path": at}, verdict["findings"])

    def test_ext_rea_record_verifies_its_nine_bound_windows(self):
        document = envelope()
        carried = record_of(document, "rea", "record")
        rows = carried["refusals"]
        bound = windows_of(document, "rea", "record")
        # The correct binding, then eight substitutions; the last two refuse under one reason
        # [CITED: slot_host/adapters/rea/tests/test_q2_admission.py].
        self.assertEqual([window["substitution"] for window in bound], [
            CORRECT, "transport", "owner_binding", "receipt", "inspector", "receipt_expiry",
            "retained_readback", "carrier.tool", "carrier.framing"])
        self.assertEqual([row["reason"] for row in rows], [
            "operation_transport_not_declared", "owner_binding_mismatch", "receipt_mismatch",
            "inspector_mismatch", "receipt_stale", "retained_readback_mismatch",
            "fixture_carrier_mismatch", "fixture_carrier_mismatch"])
        # Each of the nine names this operation of this adapter and carries the carrier the operation frames.
        message = ('{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"export_evidence_bundle",'
                   '"arguments":{}}}\n')
        self.assertEqual(slot_receipts.CARRIERS["rea", "record"], message)
        self.assertEqual({(window["route"], window["adapter_id"], window["carrier"]) for window in bound},
                         {("ext.rea.record", "rea.mcp.v1", message)})
        # The correct binding offers no adverse input on the declared wire. The transport swap is offered on
        # the alternate one. export_evidence_bundle is read back as other_tool, then without its newline.
        self.assertEqual([window["wire"] for window in bound], ["mcp_stdio", "cli_argv", *["mcp_stdio"] * 7])
        self.assertEqual(bound[0]["adverse"], {})
        self.assertEqual([window["adverse"] for window in bound[7:]], [
            {"response": message.replace("export_evidence_bundle", "other_tool")},
            {"response": message.rstrip("\n")}])
        self.assertEqual([(window["events"], window["effect_dispatches"]) for window in bound], [([], 0)] * 9)
        # Nine witness records apart from the rows: one per attempt, each used once.
        self.assertEqual(carried["observations"], bound)
        self.assertEqual(len({canonical(entry) for entry in carried["observations"]}), 9)
        self.assertEqual(carried["starts"], {"windows": 9, "events": [], "effect_dispatches": 0})
        self.assertVerified(document)
        # The claimed count is not read: it has to equal the nine attempts whose window stands.
        for claimed in (8, 10, "9", 9.0, True):
            with self.subTest(windows=claimed):
                self.assertRefused(mutated(envelope(), operation("rea", "record", "starts", "windows"), claimed),
                                   "STARTS_NOT_ZERO")

    def test_substitutions_sharing_a_reason_stay_individually_identifiable(self):
        for (slot, name), pair in SHARED.items():
            with self.subTest(slot=slot, operation=name):
                rows = refusals_of(envelope(), slot, name)
                one, other = rows[-2:]
                self.assertEqual((one["substitution"], other["substitution"]), pair)
                # One reason, transport and parked result: the adverse input and the window differ.
                for field in ("reason", "wire", "transport_reached", "installation_status", "live_status",
                              "live_admission_receipt", "promotion", "status", "rc"):
                    self.assertEqual(one[field], other[field])
                self.assertEqual(one["reason"], "fixture_carrier_mismatch")
                self.assertNotEqual(canonical(one["adverse"]), canonical(other["adverse"]))
                # The windows agree on everything but what each offered and the name.
                for field in ("route", "adapter_id", "wire", "carrier", "events", "effect_dispatches"):
                    self.assertEqual(one["window"][field], other["window"][field])
                self.assertNotEqual(one["window"]["substitution"], other["window"]["substitution"])
                self.assertNotEqual(canonical(one["window"]["adverse"]), canonical(other["window"]["adverse"]))

    def test_omitting_the_correct_binding_s_window_refuses(self):
        for slot, name in assignments():
            here = operation(slot, name)
            declared = slot_receipts.SLOTS[slot]
            carried = record_of(envelope(), slot, name)
            # The correct binding's window names the production_gates_absent attempt: no adverse input, on the
            # declared wire, for the carrier the operation frames. Its witness record stands first.
            self.assertEqual(carried["window"], {
                "route": f"ext.{slot}.{name}", "adapter_id": declared["adapter_id"], "substitution": CORRECT,
                "wire": declared["transport"], "carrier": slot_receipts.CARRIERS[slot, name], "adverse": {},
                "events": [], "effect_dispatches": 0})
            self.assertEqual(carried["observations"][0], carried["window"])
            # Only its witness record is removed. The window count of nine stands.
            document = without_observation(envelope(), slot, name, CORRECT)
            self.assertEqual(record_of(document, slot, name)["starts"]["windows"], 9)
            self.assertEqual(len(record_of(document, slot, name)["observations"]), 8)
            with self.subTest(slot=slot, operation=name, case="record removed, nine windows claimed"):
                self.assertRefused(document, "WINDOW_UNOBSERVED", "STARTS_NOT_ZERO")
            with self.subTest(slot=slot, operation=name, case="record removed, eight windows claimed"):
                # Recounted for the eight attempts left: the correct binding is still without an observed window.
                record_of(document, slot, name)["starts"]["windows"] = 8
                self.assertRefused(document, "WINDOW_UNOBSERVED")
            for label, value, code in (("absent", REMOVE, "CONTRACT_SHAPE"), ("null", None, "WINDOW_SHAPE"),
                                       ("empty", {}, "WINDOW_SHAPE"), ("a list", [], "WINDOW_SHAPE")):
                with self.subTest(slot=slot, operation=name, window=label):
                    # The operation's shape is closed: a receipt without the window is not one of this contract.
                    document = mutated(envelope(), (*here, "window"), value)
                    if value is REMOVE:
                        self.assertRefused(document, code)
                    else:
                        # A window that is not a record leaves the correct binding without a standing window.
                        self.assertRefused(document, code, *ORPHAN)
            # A substitution's window or witness record under the correct binding's name is bound to that
            # substitution's input.
            first = deepcopy(carried["observations"][1])
            with self.subTest(slot=slot, operation=name, case="a substitution's window relabeled"):
                self.assertRefused(mutated(envelope(), (*here, "window"),
                                           dict(first, substitution=CORRECT)), "WINDOW_BINDING", *ORPHAN)
            with self.subTest(slot=slot, operation=name, case="a substitution's record relabeled"):
                self.assertRefused(mutated(envelope(), (*here, "observations", 0), dict(first, substitution=CORRECT)),
                                   "WINDOW_BINDING", "WINDOW_UNUSED", "WINDOW_UNOBSERVED", "STARTS_NOT_ZERO")

    def test_omitting_either_substitution_of_a_shared_reason_refuses(self):
        for (slot, name), pair in SHARED.items():
            for omitted in pair:
                with self.subTest(slot=slot, operation=name, omitted=omitted, case="row, nine windows"):
                    # The other substitution produced the same reason, and nine windows are still counted.
                    self.assertRefused(without_refusal(slot, name, omitted), "REFUSAL_MISSING", *ORPHAN)
                with self.subTest(slot=slot, operation=name, omitted=omitted, case="row, recounted"):
                    # Recounted for the seven substitutions left: its witness record is still unused.
                    document = without_refusal(slot, name, omitted)
                    record_of(document, slot, name)["starts"]["windows"] = 8
                    self.assertRefused(document, "REFUSAL_MISSING", "WINDOW_UNUSED")
                with self.subTest(slot=slot, operation=name, omitted=omitted, case="row and record, nine windows"):
                    document = without_observation(without_refusal(slot, name, omitted), slot, name, omitted)
                    self.assertRefused(document, "REFUSAL_MISSING", "STARTS_NOT_ZERO")
                with self.subTest(slot=slot, operation=name, omitted=omitted, case="row and record, recounted"):
                    # Nothing claims the omitted attempt any more. The accepted case makes it all the same.
                    record_of(document, slot, name)["starts"]["windows"] = 8
                    self.assertRefused(document, "REFUSAL_MISSING")
                with self.subTest(slot=slot, operation=name, omitted=omitted, case="record only"):
                    # The row and its window stand, but no witness record is that window.
                    document = without_observation(envelope(), slot, name, omitted)
                    self.assertEqual(record_of(document, slot, name)["starts"]["windows"], 9)
                    self.assertRefused(document, "WINDOW_UNOBSERVED", "STARTS_NOT_ZERO")

    def test_replaying_the_surviving_witness_refuses(self):
        for (slot, name), pair in SHARED.items():
            rows = refusals_of(envelope(), slot, name)
            entries = record_of(envelope(), slot, name)["observations"]
            for omitted, surviving in (pair, pair[::-1]):
                survivor = next(row for row in rows if row["substitution"] == surviving)
                with self.subTest(slot=slot, operation=name, omitted=omitted, replayed="row"):
                    # The surviving row stands twice, unchanged: eight rows, nine windows, nine records.
                    replay = [deepcopy(row) if row["substitution"] != omitted else deepcopy(survivor)
                              for row in rows]
                    document = mutated(envelope(), operation(slot, name, "refusals"), replay)
                    self.assertEqual((len(replay), record_of(document, slot, name)["starts"]["windows"]), (8, 9))
                    self.assertRefused(document, "REFUSAL_MISSING", "REFUSAL_UNEXPECTED", *ORPHAN)
                with self.subTest(slot=slot, operation=name, omitted=omitted, replayed="record"):
                    # The surviving witness record stands twice, unchanged: the omitted attempt has none.
                    document = mutated(envelope(), observed_at(envelope(), slot, name, omitted),
                                       deepcopy(entries[1 + attempts_of(slot, name).index(surviving)]))
                    self.assertEqual(len(record_of(document, slot, name)["observations"]), 9)
                    self.assertRefused(document, "WINDOW_REPLAYED", "WINDOW_UNOBSERVED", "STARTS_NOT_ZERO")

    def test_a_relabeled_replay_refuses_for_mcp_tool_and_host_composition(self):
        # The reviewed replay: one substitution's window under the other's label, with nothing else changed.
        kinds = set()
        for (slot, name), pair in SHARED.items():
            kind = slot_receipts.BINDINGS[slot, name]["kind"]
            kinds.add(kind)
            rows = refusals_of(envelope(), slot, name)
            entries = record_of(envelope(), slot, name)["observations"]
            for copied, target in (pair, pair[::-1]):
                source = next(row for row in rows if row["substitution"] == copied)
                row = next(index for index, item in enumerate(rows) if item["substitution"] == target)
                record = 1 + attempts_of(slot, name).index(copied)
                for label, at, replay, codes in (
                    ("window", operation(slot, name, "refusals", row, "window"),
                     dict(deepcopy(source["window"]), substitution=target), ("WINDOW_BINDING", *ORPHAN)),
                    ("witness record", observed_at(envelope(), slot, name, target),
                     dict(deepcopy(entries[record]), substitution=target),
                     ("WINDOW_BINDING", "WINDOW_UNUSED", "WINDOW_UNOBSERVED", "STARTS_NOT_ZERO")),
                ):
                    with self.subTest(kind=kind, slot=slot, operation=name, copied=copied, relabeled=label):
                        # Only the substitution label changed. The wire, the carrier and the adverse input are
                        # the other attempt's, and the target's row did not offer them.
                        self.assertEqual({key: value for key, value in replay.items() if key != "substitution"},
                                         {key: value for key, value in source["window"].items()
                                          if key != "substitution"})
                        document = mutated(envelope(), at, replay)
                        self.assertEqual(record_of(document, slot, name)["starts"]["windows"], 9)
                        self.assertRefused(document, *codes)
        self.assertEqual(kinds, {"mcp_tool", "host_composition"})

    def test_no_window_stands_for_another_attempt_under_its_name(self):
        # Every attempt has a window of its own: across all nine operations, no two agree on the adapter, the
        # wire, the carrier and the adverse input. A relabel is therefore never enough.
        base = envelope()
        everything = [window(slot, name, attempt) for slot, name in assignments()
                      for attempt in (CORRECT, *attempts_of(slot, name))]
        bound = [canonical([item[field] for field in BOUND]) for item in everything]
        self.assertEqual(len(everything), 81)
        self.assertEqual(len(set(bound)), 81)
        # The reader holds a copied window as it is, and with the target's route and substitution written on it.
        # Four attempts every operation makes are taken from every other operation. Each carrier substitution
        # is taken from the other operations that make it.
        relabeled = 0
        for slot, name in assignments():
            others = [pair for pair in assignments() if pair != (slot, name)]
            plan = [(attempt, others) for attempt in (CORRECT, "transport", "receipt", "receipt_expiry")]
            plan += [(member, [pair for pair, same in SHARED.items()
                               if pair != (slot, name) and same == SHARED[slot, name]])
                     for member in SHARED.get((slot, name), ())]
            for target, sources in plan:
                mine = window(slot, name, target)
                at = (operation(slot, name, "window") if target == CORRECT else
                      operation(slot, name, "refusals", attempts_of(slot, name).index(target), "window"))
                for other, name_there in sources:
                    foreign = window(other, name_there, target)
                    # As it is, the copy names another attempt. Where the two attempts do not agree on the
                    # adapter, the wire, the carrier and the adverse input, it is bound to another's as well.
                    elsewhere = tuple(("WINDOW_BINDING",) if any(
                        canonical(foreign[field]) != canonical(mine[field]) for field in BOUND) else ())
                    with self.subTest(slot=slot, operation=name, attempt=target,
                                      window=f"ext.{other}.{name_there}.{target}"):
                        self.assertRefused(mutated(base, at, deepcopy(foreign)), "WINDOW_FOREIGN", *elsewhere,
                                           *ORPHAN)
                        # Rewritten, it is still bound to what its own attempt offered.
                        document = mutated(base, at, dict(deepcopy(foreign), route=f"ext.{slot}.{name}",
                                                           substitution=target))
                        self.assertRefused(document, "WINDOW_BINDING", *ORPHAN)
                        relabeled += 1
        # Nine operations of four attempts from eight others; two mcp_tool operations of two attempts from one
        # other; six host_composition operations of two attempts from five others.
        self.assertEqual(relabeled, 9 * 4 * 8 + 2 * 2 * 1 + 6 * 2 * 5)

    def test_another_operation_s_row_does_not_stand_for_its_twin(self):
        # These rows agree on substitution, reason, wire, adverse input and parked result. The window names the
        # operation: by its route, and by the carrier that operation frames.
        for slot, twin_of, name in (("craft-anything", "record", "replay"), ("rea", "record", "compare")):
            with self.subTest(slot=slot, operation=name):
                twin = refusals_of(envelope(), slot, twin_of)[6]
                rows = refusals_of(envelope(), slot, name)
                self.assertEqual(dict(twin, window=None), dict(rows[6], window=None))
                self.assertEqual(twin["window"]["substitution"], rows[6]["window"]["substitution"])
                self.assertEqual(twin["window"]["carrier"], slot_receipts.CARRIERS[slot, twin_of])
                self.assertNotEqual(twin["window"]["carrier"], slot_receipts.CARRIERS[slot, name])
                here = operation(slot, name, "refusals", 6)
                self.assertRefused(mutated(envelope(), here, deepcopy(twin)), "WINDOW_FOREIGN", "WINDOW_BINDING",
                                   *ORPHAN)
                # Under the target's route, the twin's window still carries the twin's carrier.
                under = dict(deepcopy(twin["window"]), route=f"ext.{slot}.{name}")
                self.assertRefused(mutated(envelope(), (*here, "window"), under), "WINDOW_BINDING", *ORPHAN)

    def test_the_adverse_input_belongs_to_its_substitution(self):
        for slot, name in SHARED:
            rows = refusals_of(envelope(), slot, name)
            one, other = rows[-2:]
            here = operation(slot, name, "refusals")
            swapped = list(rows)
            swapped[6], swapped[7] = dict(one, adverse=deepcopy(other["adverse"])), dict(
                other, adverse=deepcopy(one["adverse"]))
            with self.subTest(slot=slot, operation=name, case="swapped"):
                self.assertRefused(mutated(envelope(), here, swapped), "ADVERSE_MISMATCH")
            with self.subTest(slot=slot, operation=name, case="one input for both"):
                self.assertRefused(mutated(envelope(), (*here, 7, "adverse"), deepcopy(one["adverse"])),
                                   "ADVERSE_MISMATCH")
            for adverse in ({}, None, {"response": "other_tool"}, {"argv": [""]}, []):
                with self.subTest(slot=slot, operation=name, adverse=adverse):
                    self.assertRefused(mutated(envelope(), (*here, 6, "adverse"), adverse), "ADVERSE_MISMATCH")
        # rust-anything.record refuses the other subcommand and the invalid typed argv under different reasons.
        rows = refusals_of(envelope(), "rust-anything", "record")[-2:]
        self.assertEqual([(row["substitution"], row["reason"], row["adverse"], row["transport_reached"])
                          for row in rows], [
            ("carrier.subcommand", "fixture_carrier_mismatch", {"response": ["other-subcommand", "fixture-target"]}, True),
            ("carrier.argv", "fixture_carrier_invalid", {"argv": [""]}, False)])

    def test_a_window_is_a_closed_zero_record_bound_to_its_attempt(self):
        for slot, name in assignments():
            here = operation(slot, name, "refusals")
            rows = refusals_of(envelope(), slot, name)
            for index in (0, 7):
                at = (*here, index)
                own = window(slot, name, rows[index]["substitution"])
                # A window that is not its attempt's record leaves that attempt without a standing window.
                for steps, value, code in (
                    (("window", "events"), ["os.exec"], "STARTS_NOT_ZERO"),
                    (("window", "events"), "", "STARTS_NOT_ZERO"),
                    (("window", "effect_dispatches"), 1, "STARTS_NOT_ZERO"),
                    (("window", "effect_dispatches"), True, "STARTS_NOT_ZERO"),
                    (("window", "effect_dispatches"), False, "STARTS_NOT_ZERO"),
                    (("window", "effect_dispatches"), 0.0, "STARTS_NOT_ZERO"),
                    (("window",), None, "WINDOW_SHAPE"), (("window",), {}, "WINDOW_SHAPE"),
                    (("window",), [], "WINDOW_SHAPE"),
                    (("window",), {**own, "control": ["os.exec"]}, "WINDOW_SHAPE"),
                    (("window",), {key: value for key, value in own.items() if key != "route"}, "WINDOW_SHAPE"),
                    (("window",), {key: value for key, value in own.items() if key != "carrier"}, "WINDOW_SHAPE"),
                    (("window", "route"), REMOVE, "WINDOW_SHAPE"),
                    (("window",), REMOVE, "CONTRACT_SHAPE"),
                    (("adverse",), REMOVE, "CONTRACT_SHAPE"), (("wire",), REMOVE, "CONTRACT_SHAPE"),
                ):
                    with self.subTest(slot=slot, operation=name, row=index, path=steps, value=value):
                        self.assertRefused(mutated(envelope(), (*at, *steps), value), code, *ORPHAN)
                # A row's own field does not unbind its window.
                for steps, value, code in (
                    (("adverse",), {"reply": {}}, "ADVERSE_MISMATCH"), (("adverse",), [], "ADVERSE_MISMATCH"),
                    (("wire",), "fixture.v1", "TRANSPORT_SWAP"), (("promotion",), True, "PARKED_GATE"),
                ):
                    with self.subTest(slot=slot, operation=name, row=index, path=steps, value=value):
                        self.assertRefused(mutated(envelope(), (*at, *steps), value), code)
                # A row without a substitution, or under one this operation does not make, is none of its attempts.
                for value in (REMOVE, None, "fixture.v1", ["transport"]):
                    with self.subTest(slot=slot, operation=name, row=index, substitution=value):
                        self.assertRefused(mutated(envelope(), (*at, "substitution"), value),
                                           "REFUSAL_MISSING", "REFUSAL_UNEXPECTED", *ORPHAN)

    def test_observations_are_the_witness_s_own_records(self):
        for slot, name in assignments():
            here = operation(slot, name, "observations")
            entries = record_of(envelope(), slot, name)["observations"]
            declared = slot_receipts.SLOTS[slot]
            with self.subTest(slot=slot, operation=name, case="not a list"):
                for value in ({}, "", None):
                    self.assertRefused(mutated(envelope(), here, value), "CONTRACT_SHAPE", "STARTS_NOT_ZERO")
            with self.subTest(slot=slot, operation=name, case="absent"):
                self.assertRefused(mutated(envelope(), here, REMOVE), "CONTRACT_SHAPE")
            with self.subTest(slot=slot, operation=name, case="none"):
                self.assertRefused(mutated(envelope(), here, []), "WINDOW_UNOBSERVED", "STARTS_NOT_ZERO")
            # Each window is observed once: an observation used by no attempt, or standing twice, refuses.
            with self.subTest(slot=slot, operation=name, case="one extra"):
                self.assertRefused(mutated(envelope(), here, [*entries, deepcopy(entries[0])]), "WINDOW_REPLAYED")
            with self.subTest(slot=slot, operation=name, case="all doubled"):
                doubled = [deepcopy(entry) for entry in entries for _ in range(2)]
                self.assertRefused(mutated(envelope(), here, doubled), "WINDOW_REPLAYED")
            with self.subTest(slot=slot, operation=name, case="a stranger"):
                stranger = dict(deepcopy(entries[1]), substitution="conform")
                self.assertRefused(mutated(envelope(), here, [*entries, stranger]), "WINDOW_FOREIGN",
                                   "WINDOW_UNUSED")
            # Resolution is by content: the order of the witness's records and of the rows is not part of it.
            rows = record_of(envelope(), slot, name)["refusals"]
            with self.subTest(slot=slot, operation=name, case="reordered"):
                self.assertVerified(mutated(envelope(), here, list(reversed(entries))))
            with self.subTest(slot=slot, operation=name, case="reordered rows"):
                self.assertVerified(mutated(envelope(), operation(slot, name, "refusals"), list(reversed(rows))))
            # One record of its own: closed, zero, and bound to the attempt it names.
            last = attempts_of(slot, name)[-1]
            at = observed_at(envelope(), slot, name, last)
            for steps, value, code in (
                ((), None, "WINDOW_SHAPE"), ((), [], "WINDOW_SHAPE"),
                (("route",), REMOVE, "WINDOW_SHAPE"), (("carrier",), REMOVE, "WINDOW_SHAPE"),
                (("events",), ["os.exec"], "STARTS_NOT_ZERO"), (("effect_dispatches",), 1, "STARTS_NOT_ZERO"),
                (("route",), f"ext.{slot}.conform", "WINDOW_FOREIGN"),
                (("substitution",), "conform", "WINDOW_FOREIGN"),
                (("substitution",), REMOVE, "WINDOW_SHAPE"), (("substitution",), ["carrier"], "WINDOW_FOREIGN"),
                (("wire",), declared["alternate"], "WINDOW_BINDING"),
                (("adapter_id",), "fixture.v1", "WINDOW_BINDING"),
                (("carrier",), "another carrier", "WINDOW_BINDING"),
                (("adverse",), {}, "WINDOW_BINDING"),
            ):
                with self.subTest(slot=slot, operation=name, path=steps, value=value):
                    self.assertRefused(mutated(envelope(), (*at, *steps), value), code, "WINDOW_UNUSED",
                                       "WINDOW_UNOBSERVED", "STARTS_NOT_ZERO")

    def test_an_older_shape_of_the_evidence_is_held_as_a_shape_refusal(self):
        # The shape of the reviewed commit: each row with a window of its own labelling, no window for the
        # correct binding and no witness records. The shape before it: rows without a substitution or a window.
        reviewed = envelope()
        for slot, name in assignments():
            own = record_of(reviewed, slot, name)
            del own["window"], own["observations"]
            for row in own["refusals"]:
                row["window"] = {key: row["window"][key]
                                 for key in ("route", "substitution", "events", "effect_dispatches")}
        self.assertEqual(sorted(record_of(reviewed, "rea", "record")),
                         ["binding", "parked", "refusals", "route", "starts"])
        self.assertRefused(reviewed, "CONTRACT_SHAPE")
        older = deepcopy(reviewed)
        for slot, name in assignments():
            for row in record_of(older, slot, name)["refusals"]:
                for key in ("substitution", "adverse", "window"):
                    del row[key]
        self.assertRefused(older, "CONTRACT_SHAPE")


class RefusalReadbackTests(ReceiptCase):
    """SLOT_REFUSAL_READBACK_B2: one parked refusal, its cause and its target on every face."""

    def test_one_parked_refusal_its_cause_and_its_target_reach_every_face(self):
        document = envelope()
        record = evidence(document, 1, READBACK)
        request_digest = "2a84028b24930a76052814791c2402d354c355621b4b6d21720006fb8288857f"
        reason = "Local-open retention is unavailable. Check the Tools Unix service and REA_RETENTION_SRC."
        self.assertEqual((record["slot_id"], record["route"], record["request_id"], record["default_installation"],
                          record["target_installation"], record["reason"]),
                         ("rea", "host.behaviour.record", "12345678-args-test", "local-1", "local-2", reason))
        for origin in ("local", "owner"):
            for face in ("cli", "mcp", "json"):
                with self.subTest(origin=origin, face=face):
                    answer = record["origins"][origin]["faces"][face]["reply"]
                    self.assertEqual((answer["code"], answer["ok"], answer["result"], answer["request_id"]),
                                     ("LIVE_EXECUTION_PARKED", False, {}, "12345678-args-test"))
                    self.assertEqual(answer["effective_request_sha256"], request_digest)
                    self.assertEqual(answer["not_verified"][0], reason)
                    self.assertEqual(len(answer["not_verified"]), 2 if origin == "local" else 1)
                    if origin == "local":
                        published = json.loads(answer["not_verified"][1][len("rea.slot.project refusal: "):])
                        self.assertEqual(published["failed_predicate"], "local_open_retention_ready")
                        self.assertEqual(published["retry_condition"]["automatic_retry"], False)
                        self.assertEqual(published["next_action"], {
                            "route_id": "host.slot.inspect",
                            "arguments": {"request_id": "readback:" + request_digest, "slot_id": "rea",
                                          "installation_ref": "local-2"}})
        for face in ("cli", "mcp"):
            with self.subTest(readback=face):
                answer = record["readback"]["faces"][face]["reply"]
                self.assertEqual((record["readback"]["route"], answer["code"],
                                  answer["result"]["payload"]["selected_installation_ref"],
                                  answer["result"]["payload"]["slot"]["slot_id"]),
                                 ("host.slot.inspect", "OK", "local-2", "rea"))
                self.assertEqual(answer["request_id"], "readback:" + request_digest)
                # The normalized digest of the readback request, not of the record request.
                self.assertEqual(answer["effective_request_sha256"], INSPECT_DIGEST)
        # Six refusals and two readbacks, one measured window each.
        self.assertEqual(record["starts"], {"windows": 8, "events": [], "effect_dispatches": 0})
        self.assertVerified(document)

    def test_refuses_a_transport_swap_on_any_face(self):
        faces = evidence(envelope(), 1, READBACK)["origins"]["local"]["faces"]
        cli_delivery, mcp_delivery = deepcopy(faces["cli"]["delivery"]), deepcopy(faces["mcp"]["delivery"])
        for origin in slot_receipts.ORIGINS:
            own = evidence(envelope(), 1, READBACK)["origins"][origin]["faces"]
            base = readback("origins", origin, "faces")
            for face, foreign in (("mcp", cli_delivery), ("cli", mcp_delivery)):
                with self.subTest(origin=origin, face=face):
                    self.assertRefused(mutated(envelope(), (*base, face, "delivery"), foreign), "TRANSPORT_SWAP")
            with self.subTest(origin=origin, face="json"):
                entry = {"reply": deepcopy(own["json"]["reply"]), "delivery": cli_delivery}
                self.assertRefused(mutated(envelope(), (*base, "json"), entry), "TRANSPORT_SWAP")
            with self.subTest(origin=origin, case="no delivery"):
                self.assertRefused(mutated(envelope(), (*base, "mcp", "delivery"), REMOVE), "CONTRACT_SHAPE")
        for path in (readback("origins", "local", "faces", "json"), readback("origins", "owner", "faces", "cli"),
                     readback("origins", "owner"), readback("readback", "faces", "mcp")):
            with self.subTest(removed=path):
                self.assertRefused(mutated(envelope(), path, REMOVE), "FACE_MISSING")
        for path, value in (
            (readback("origins", "local", "faces", "router"), {"reply": faces["json"]["reply"]}),
            (readback("origins", "cache"), {"faces": {}}),
            (readback("readback", "faces", "json"), {"reply": faces["json"]["reply"]}),
        ):
            with self.subTest(undeclared=path):
                self.assertRefused(mutated(envelope(), path, value), "TRANSPORT_SWAP")

    def test_refuses_a_refusal_that_is_not_the_parked_record_refusal(self):
        for changes in ({"code": "OK", "ok": True, "result": {"ok": True}}, {"request_id": "87654321-args-test"},
                        {"op": "rea.slot.router"}, {"schema": "vp.control.reply/v2"}, {"evidence": ["evidence:1"]}):
            with self.subTest(changes=changes):
                self.assertRefused(all_refusals(envelope(), **changes), "REFUSAL_NOT_PARKED")
        for path, value, code in (
            (readback("route"), "ext.rea.record", "ROUTE_MISMATCH"),
            (readback("request_id"), "87654321-args-test", "REFUSAL_NOT_PARKED"),
            (readback("reason"), "Local-open retention is unavailable.", "REFUSAL_NOT_PARKED"),
        ):
            with self.subTest(path=path):
                self.assertRefused(mutated(envelope(), path, value), code)
        # One face carries the carrier envelope digest instead of the normalized request digest.
        document = mutated(envelope(), readback("origins", "local", "faces", "mcp", "reply",
                                                "effective_request_sha256"), ENVELOPE_DIGEST)
        self.assertRefused(document, "EFFECTIVE_DIGEST", "REPLY_DIVERGES", "DELIVERY_MISMATCH")
        self.assertRefused(redeliver(document), "EFFECTIVE_DIGEST", "REPLY_DIVERGES")
        self.assertRefused(all_refusals(envelope(), not_verified=[]), "REASON_MISMATCH")
        self.assertRefused(all_refusals(envelope(), not_verified=["Local-open retention is unavailable."]),
                           "REASON_MISMATCH", "CAUSE_MISMATCH")

    def test_refuses_a_lost_cause(self):
        def unpack(record):
            record["next_action"]["arguments"].pop("installation_ref")

        def next_route(record):
            record["next_action"].update(route_id="host.behaviour.replay")

        for label, change, codes in (
            ("predicate", lambda record: record.update(failed_predicate="installation_ready"),
             ("CAUSE_MISMATCH",)),
            ("retry", lambda record: record["retry_condition"].update(automatic_retry=True),
             ("CAUSE_MISMATCH",)),
            ("timeout", lambda record: record["retry_condition"].update(readback_timeout_ms=500),
             ("CAUSE_MISMATCH",)),
            # The retry numbers keep their JSON type: true and 1.0 are not the integer 1.
            ("readbacks as a bool", lambda record: record["retry_condition"].update(max_readbacks=True),
             ("CAUSE_MISMATCH",)),
            ("readbacks as a float", lambda record: record["retry_condition"].update(max_readbacks=1.0),
             ("CAUSE_MISMATCH",)),
            ("timeout as a float", lambda record: record["retry_condition"].update(readback_timeout_ms=5000.0),
             ("CAUSE_MISMATCH",)),
            ("retry as a list", lambda record: record.update(retry_condition=["predicate"]), ("CAUSE_MISMATCH",)),
            ("generation", lambda record: record.update(exchange_generation="f" * 64), ("CAUSE_MISMATCH",)),
            ("request digest", lambda record: record.update(request_sha256=ENVELOPE_DIGEST),
             ("CAUSE_MISMATCH",)),
            ("route", lambda record: record.update(route_id="host.behaviour.replay"), ("CAUSE_MISMATCH",)),
            ("next route", next_route, ("ROUTE_MISMATCH",)),
            ("next target", lambda record: record["next_action"]["arguments"].update(installation_ref="local-1"),
             ("TARGET_MISMATCH",)),
            ("no target", unpack, ("TARGET_MISMATCH",)),
            ("no retry", lambda record: record.pop("retry_condition"), ("CAUSE_MISMATCH",)),
        ):
            with self.subTest(case=label):
                self.assertRefused(rediagnose(envelope(), change), *codes)
        # The record is not published in the comparison form of its parsed value.
        document = deepcopy(envelope())
        for entry in evidence(document, 1, READBACK)["origins"]["local"]["faces"].values():
            notes = entry["reply"]["not_verified"]
            record = json.loads(notes[1][len(slot_receipts.DIAGNOSTIC_PREFIX):])
            notes[1] = slot_receipts.DIAGNOSTIC_PREFIX + json.dumps(record)
        self.assertRefused(redeliver(document), "CAUSE_MISMATCH")
        # No published readback record on one local face; the faithful carriers redeliver it.
        self.assertRefused(all_refusals(envelope(), not_verified=[slot_receipts.RETENTION_UNAVAILABLE]),
                           "CAUSE_MISMATCH")
        for face in slot_receipts.FACES:
            document = mutated(envelope(), readback("origins", "local", "faces", face, "reply", "not_verified"),
                               [slot_receipts.RETENTION_UNAVAILABLE])
            codes = ("CAUSE_MISMATCH", "REPLY_DIVERGES") + (() if face == "json" else ("DELIVERY_MISMATCH",))
            with self.subTest(face=face):
                self.assertRefused(document, *codes)
        # The owner origin refuses after normalization and publishes no record.
        record_text = slot_receipts.DIAGNOSTIC_PREFIX + canonical(diagnostic())
        document = mutated(envelope(), readback("origins", "owner", "faces", "mcp", "reply", "not_verified"),
                           [slot_receipts.RETENTION_UNAVAILABLE, record_text])
        self.assertRefused(redeliver(document), "REASON_MISMATCH", "REPLY_DIVERGES")

    def test_refuses_the_default_installation_as_the_target(self):
        for path, value, codes in (
            (readback("target_installation"), "local-1", ("TARGET_MISMATCH",)),
            (readback("default_installation"), "local-2", ("TARGET_MISMATCH",)),
            (readback("installations"), ["local-1", "local-2", "local-2"],
             ("TARGET_MISMATCH", "READBACK_MISMATCH")),
            (readback("installations"), ["local-1"], ("TARGET_MISMATCH", "READBACK_MISMATCH")),
        ):
            with self.subTest(path=path, value=value):
                self.assertRefused(mutated(envelope(), path, value), *codes)

    def test_each_carrier_delivers_the_reply_its_own_way(self):
        base = readback("origins", "owner", "faces")
        for path, value in (
            ((*base, "cli", "delivery", "exit"), 0),
            ((*base, "cli", "delivery", "stderr"), ""),
            ((*base, "cli", "delivery", "stdout"), "{}\n"),
            ((*base, "mcp", "delivery", "is_error"), False),
            ((*base, "mcp", "delivery", "text"), "{}"),
        ):
            with self.subTest(path=path):
                self.assertRefused(mutated(envelope(), path, value), "DELIVERY_MISMATCH")
        self.assertRefused(mutated(envelope(), readback("readback", "faces", "cli", "delivery", "exit"), 16),
                           "DELIVERY_MISMATCH")
        self.assertRefused(mutated(envelope(), readback("readback", "faces", "mcp", "delivery", "is_error"), True),
                           "DELIVERY_MISMATCH")

    def test_requires_the_readback_to_inspect_the_named_target(self):
        self.assertRefused(mutated(envelope(), readback("readback", "route"), "host.slot.list"), "ROUTE_MISMATCH")
        for label, change, code in (
            ("request", lambda answer: answer.update(request_id=slot_receipts.REQUEST_ID), "READBACK_MISMATCH"),
            ("refused", lambda answer: answer.update(code=slot_receipts.PARKED, ok=False, result={}),
             "READBACK_MISMATCH"),
            ("not verified", lambda answer: answer.update(not_verified=["x"]), "READBACK_MISMATCH"),
            ("slot", lambda answer: answer["result"]["payload"]["slot"].update(slot_id="craft-anything"),
             "SLOT_MISMATCH"),
            ("default", lambda answer: answer["result"]["payload"].update(selected_installation_ref="local-1"),
             "TARGET_MISMATCH"),
            ("installations", lambda answer: answer["result"]["payload"].update(
                installation_refs=["local-2", "local-1"]), "READBACK_MISMATCH"),
        ):
            with self.subTest(case=label):
                self.assertRefused(all_readbacks(envelope(), change), code)
        # One face answers another inspect request; one readback face names the default installation.
        document = mutated(envelope(), readback("readback", "faces", "mcp", "reply", "effective_request_sha256"),
                           "b" * 64)
        self.assertRefused(redeliver(document), "INSPECT_DIGEST", "REPLY_DIVERGES")
        document = mutated(envelope(), readback("readback", "faces", "cli", "reply", "result", "payload",
                                                "selected_installation_ref"), "local-1")
        self.assertRefused(redeliver(document), "TARGET_MISMATCH", "REPLY_DIVERGES")

    def test_both_inspect_faces_answer_the_pinned_readback_request(self):
        # The accepted readback case compares this field with the digest of the normalized inspect request.
        self.assertEqual(slot_receipts.INSPECT_DIGEST, INSPECT_DIGEST)
        faces = evidence(envelope(), 1, READBACK)["readback"]["faces"]
        self.assertEqual({entry["reply"]["effective_request_sha256"] for entry in faces.values()},
                         {INSPECT_DIGEST})
        # A well-formed digest shared by both faces under faithful deliveries is another request's answer.
        for label, value in (
            ("the parked record digest", slot_receipts.REQUEST_DIGEST),
            ("the record carrier envelope digest", ENVELOPE_DIGEST),
            ("the inspect carrier envelope digest", INSPECT_ENVELOPE_DIGEST),
            ("uppercase pin", INSPECT_DIGEST.upper()),
            ("unrelated", "f" * 64),
            ("absent", None),
        ):
            with self.subTest(digest=label):
                document = all_readbacks(envelope(), lambda answer, value=value: answer.update(
                    effective_request_sha256=value))
                self.assertRefused(document, "INSPECT_DIGEST")
        # One face carrying another request's digest refuses INSPECT_DIGEST: under its stale delivery,
        # and under a faithful one together with REPLY_DIVERGES.
        for face in slot_receipts.READBACK_FACES:
            with self.subTest(face=face):
                at = readback("readback", "faces", face, "reply", "effective_request_sha256")
                document = mutated(envelope(), at, slot_receipts.REQUEST_DIGEST)
                self.assertRefused(document, "INSPECT_DIGEST", "DELIVERY_MISMATCH", "REPLY_DIVERGES")
                self.assertRefused(redeliver(document), "INSPECT_DIGEST", "REPLY_DIVERGES")

    def test_the_receipt_the_diagnostic_and_both_replies_name_the_parked_slot(self):
        self.assertEqual(slot_receipts.READBACK_SLOT, "rea")
        self.assertIn(slot_receipts.READBACK_SLOT, slot_receipts.SLOTS)
        # The same foreign slot on every face agrees with itself and is still not the parked request's slot.
        for slot in ("beta", "craft-anything", "rust-anything", ""):
            with self.subTest(slot=slot):
                self.assertRefused(slot_on_every_face(envelope(), slot), "SLOT_MISMATCH", "TARGET_MISMATCH")
        # Each face is bound on its own.
        self.assertRefused(mutated(envelope(), readback("slot_id"), "beta"), "SLOT_MISMATCH")
        self.assertRefused(rediagnose(envelope(), lambda record: record["next_action"]["arguments"].update(
            slot_id="beta")), "TARGET_MISMATCH")
        self.assertRefused(all_readbacks(envelope(), lambda answer: answer["result"]["payload"]["slot"].update(
            slot_id="beta")), "SLOT_MISMATCH")
        document = mutated(envelope(), readback("readback", "faces", "mcp", "reply", "result", "payload", "slot",
                                                "slot_id"), "beta")
        self.assertRefused(redeliver(document), "SLOT_MISMATCH", "REPLY_DIVERGES")
        # A receipt that names the parked slot does not lend it to another slot's readback record.
        foreign = slot_on_every_face(envelope(), "beta")
        evidence(foreign, 1, READBACK)["slot_id"] = "rea"
        self.assertRefused(foreign, "SLOT_MISMATCH", "TARGET_MISMATCH")

    def test_starts_stay_zero_for_every_window(self):
        for field, value in (("events", ["socket.__new__"]), ("effect_dispatches", 1), ("windows", 7),
                             ("windows", True)):
            with self.subTest(field=field, value=value):
                self.assertRefused(mutated(envelope(), readback("starts", field), value), "STARTS_NOT_ZERO")


class TerminalReportTests(ReceiptCase):
    def test_selects_the_last_terminal_line_of_a_captured_output(self):
        line = fixture_capture(EXACT_MODULE)["report"]
        captured = (f"test ({EXACT_TEST}) ... ok\ntest ({ALPHA}) ... ok\n"
                    '{"status": "HOLD", "reason": "fixture probe", "path": "x"}\n'
                    "Ran 3 tests in 0.000s\n\nOK\n" + line)
        self.assertEqual(slot_receipts.terminal_report(captured), line)
        self.assertEqual(slot_receipts.terminal_report(captured.rstrip("\n")), line.rstrip("\n"))
        self.assertVerified(rerun(envelope(), 0, slot_receipts.terminal_report(captured)))
        for silent in ("", "ok\n", "Ran 0 tests\n", '{"reason": "no status"}\n'):
            with self.subTest(silent=silent):
                self.assertIsNone(slot_receipts.terminal_report(silent))
        with self.assertRaises(TypeError):
            slot_receipts.terminal_report(b"{}")


class HostileEnvelopeTests(ReceiptCase):
    """The reader is total on any JSON text: a damaged envelope is held, never raised."""

    def test_deep_records_never_drive_the_comparison_into_recursion(self):
        # Two witness records of one operation are compared with each other, so both sides are the envelope's.
        # The comparison stops at a bounded depth: nothing a contract carries nests that deep.
        self.assertTrue(slot_receipts._same(*([[[1]]],) * 2))
        nest = []
        for _ in range(17):
            nest = [nest]
        self.assertFalse(slot_receipts._same(nest, nest))
        for depth in (17, 600, 5000):
            with self.subTest(depth=depth):
                document = envelope()
                entries = record_of(document, "rea", "record")["observations"]
                for index in (1, 2):
                    entries[index]["adverse"] = "__DEEP__"
                text = json.dumps(document).replace('"__DEEP__"', "[" * depth + "]" * depth)
                verdict = self.assertRefused(text, "WINDOW_BINDING", "WINDOW_UNUSED", "WINDOW_UNOBSERVED",
                                             "STARTS_NOT_ZERO")
                self.assertEqual(set(verdict), {"status", "reasons", "findings", "tree", "contracts"})
                self.assertEqual(verdict["contracts"], [READBACK])

    def test_random_edits_are_held_and_only_the_untouched_envelope_verifies(self):
        text = json.dumps(envelope())
        rng = random.Random(1128)
        captures = [fixture_capture(EXACT_MODULE), fixture_capture(READBACK_MODULE)]
        verified = 0
        for step in range(1500):
            document = damaged(text, rng)
            raw = json.dumps(document)
            for form in (raw, raw.encode("utf-8")):
                with self.subTest(step=step):
                    verdict = slot_receipts.verify(form, runner_captures=captures,
                                                   observations=observed()["retained"])
                    self.assertEqual(set(verdict), {"status", "reasons", "findings", "tree", "contracts"})
                    self.assertEqual(verdict["status"] == "HOLD", bool(verdict["findings"]))
                    self.assertEqual(verdict["reasons"],
                                     list(dict.fromkeys(finding["code"] for finding in verdict["findings"])))
                    if verdict["status"] == "OK":
                        # Only edits that cancel out leave the envelope intact.
                        self.assertEqual(document, json.loads(text))
                        verified += 1
        self.assertGreater(verified, 0)
        self.assertLess(verified, 150)


class FrozenContractTests(unittest.TestCase):
    """The frozen tables equal the accepted sources of this tree, read as data."""

    def test_reader_uses_only_the_standard_library(self):
        reader_path = Path(slot_receipts.__file__).resolve()
        self.assertEqual(Path(runtime_trace.__file__).resolve(), reader_path.with_name("runtime_trace.py"))
        self.assertIs(slot_receipts.verify_trace, runtime_trace.verify_trace)
        for module, stdlib in ((slot_receipts, {"hashlib", "json", "re"}),
                               (runtime_trace, {"hashlib", "re", "zlib"})):
            with self.subTest(module=module.__name__):
                source = Path(module.__file__).read_text(encoding="utf-8")
                imported, sibling = set(), []
                for node in ast.walk(ast.parse(source)):
                    if isinstance(node, ast.Import):
                        imported.update(alias.name.split(".")[0] for alias in node.names)
                    elif isinstance(node, ast.ImportFrom):
                        if module is slot_receipts and node.module == "runtime_trace":
                            sibling.append((node.level, [(alias.name, alias.asname) for alias in node.names]))
                        else:
                            self.assertEqual(node.level, 0)
                            imported.add(node.module.split(".")[0])
                expected = [(0, [("verify_trace", None)]), (1, [("verify_trace", None)])]
                self.assertEqual(sorted(sibling), expected if module is slot_receipts else [])
                self.assertEqual(imported, stdlib)
                self.assertLessEqual(imported, sys.stdlib_module_names)
                for dynamic in ("import_module", "__import__", "subprocess", "socket", "system("):
                    self.assertNotIn(dynamic, source)

    def test_slot_matrix_matches_the_accepted_manifests(self):
        for slot, declared in slot_receipts.SLOTS.items():
            with self.subTest(slot=slot):
                manifest = json.loads(accepted("slot_host", "adapters", slot, f"{slot}.slot.json"))
                transport = manifest["transport"]
                self.assertEqual(transport["kind"], declared["transport"])
                self.assertEqual(transport["framing"], declared["framing"])
                self.assertEqual([row["kind"] for row in transport["alternates"]], [declared["alternate"]])
                self.assertEqual(manifest["capabilities"]["adapter_identity"]["adapter_id"],
                                 declared["adapter_id"])
                self.assertEqual(manifest["status"], "not_installed")
                self.assertEqual([row["id"] for row in manifest["operations"]], list(slot_receipts.OPERATIONS))
                for row in manifest["operations"]:
                    # Canonical JSON text: a bool, an integer and a float differ there.
                    self.assertEqual(canonical(row["binding"]), canonical(slot_receipts.BINDINGS[slot, row["id"]]))
                    self.assertTrue(slot_receipts._same(row["binding"], slot_receipts.BINDINGS[slot, row["id"]]))

    def test_runner_selection_and_skip_tables_match_the_accepted_runner(self):
        source = accepted("slot_host", "retention_fixture", "run.py")
        self.assertEqual(slot_receipts.DISCOVERY_ROOTS, assigned(source, "_DISCOVERY_ROOTS"))
        self.assertEqual(slot_receipts.CODEFACTS, assigned(source, "_CODEFACTS", frozenset=frozenset))
        admitted = assigned(source, "_MODULE", re=re)
        self.assertEqual(slot_receipts._ADMITTED_MODULE.pattern, admitted.pattern)
        self.assertEqual(slot_receipts._ADMITTED_MODULE.flags, admitted.flags)
        self.assertEqual(slot_receipts.LIVE_STUBS, assigned(source, "_LIVE_STUBS"))
        self.assertEqual(len(slot_receipts.LIVE_STUBS), 23)
        self.assertEqual(set(slot_receipts.LIVE_STUBS.values()),
                         {"owner-pending: MAIN", "owner-pending: T01", "owner-pending: T03", "owner-pending: T04",
                          "owner-pending: T05", "owner-pending: T06"})
        for contract in slot_receipts.CONTRACTS.values():
            self.assertNotIn(contract["test"], slot_receipts.LIVE_STUBS)
        # run.py derives the flag from the reason and the discovery allowlist, and fails on a required skip.
        self.assertIn('"owner-pending" in reason.lower()', source)
        self.assertIn("and (discover is None or _LIVE_STUBS.get(test.id()) != reason)", source)
        self.assertIn('if any(skip["required"] for skip in skipped):', source)
        self.assertIn('reasons.append("REQUIRED_OWNER_PENDING")', source)
        self.assertIn('mode.add_argument("--discover", choices=_DISCOVERY_ROOTS', source)
        self.assertIn("not args.modules or any(", source)
        self.assertIn("name not in _CODEFACTS and not _MODULE.fullmatch(name)", source)
        self.assertIn('"discover": discover, "modules": list(modules)', source)
        self.assertIn("modules = selection if discover is None else ()", source)
        self.assertIn('loader.discover(str(start), pattern="test_*.py", top_level_dir=str(rea))', source)

    def test_live_gate_names_match_the_accepted_admission(self):
        source = accepted("slot_host", "adapters", "rea", "admission.py")
        self.assertEqual(slot_receipts.LIVE_GATES, assigned(source, "_LIVE_GATES"))
        self.assertEqual(LIVE_GATES, assigned(source, "_LIVE_GATES"))
        self.assertIn('"live_gates": dict.fromkeys(_LIVE_GATES, "AUSENTE")', source)

    def test_attempt_table_is_the_accepted_case_s_round_trips(self):
        # The accepted case read as source: every substitution it makes and what it offers each round trip.
        source = accepted("slot_host", "adapters", "rea", "tests", "test_q2_admission.py")
        *module, case, name = EXACT_TEST.rsplit(".", 2)
        case = method(source, case, name)
        # Nine call sites: the correct binding, the transport swap, one loop over five identities,
        # then two carriers for each binding kind.
        trips = calls(case, "round_trip")
        self.assertEqual(len(trips), 9)
        self.assertEqual([ast.literal_eval(node.args[0]) for node in trips[:2]],
                         ["production_gates_absent", "operation_transport_not_declared"])
        self.assertEqual([(keyword.arg, ast.literal_eval(keyword.value)) for keyword in trips[1].keywords
                          if keyword.arg == "reaches_transport"], [("reaches_transport", False)])
        # Each identity the case loops over is offered the inputs its record names.
        loop = next(node for node in ast.walk(case) if isinstance(node, ast.For)
                    and isinstance(node.target, ast.Tuple)
                    and [part.id for part in node.target.elts if isinstance(part, ast.Name)] == ["reason", "changes"])
        self.assertIn(trips[2], list(ast.walk(loop)))
        self.assertEqual([(ast.literal_eval(row.elts[0]), sorted(ast.literal_eval(key) for key in row.elts[1].keys))
                          for row in loop.iter.elts],
                         [(attempt[1], sorted(attempt[2])) for attempt in slot_receipts.IDENTITY_ATTEMPTS])
        # Two adverse records are words, not values: an identity reissued under the owner's inspector
        # principal, and a clock at the receipt's expiry. The accepted-case test measures what each stands for.
        self.assertEqual([slot_receipts.IDENTITY_ATTEMPTS[index][2] for index in (2, 3)],
                         [{"inspector": "reissued"}, {"now": "expires_at"}])
        # What the transport echoes back, or the argv that never reaches it.
        self.assertEqual([ast.dump(node.keywords[0].value, annotate_fields=False) for node in trips[3:]],
                         [expression(text) for text in (
                             '("other-subcommand", "fixture-target")', '[""]',
                             'expected_message.replace(binding.operation_binding["tool"].encode(), b"other_tool")',
                             r'expected_message.rstrip(b"\n")',
                             '("other.tool", native_call)', '(mini_tool, "other_native_call")')])
        framed = sorted((node for node in ast.walk(case) if isinstance(node, ast.Assign)
                         and any(isinstance(target, ast.Name) and target.id in ("export", "compare")
                                 for target in node.targets)), key=lambda node: node.lineno)
        for operation, node in zip(("record", "compare"), framed):
            with self.subTest(message=operation):
                # The table derives both adverse messages from the message the case frames for that tool.
                message = ast.literal_eval(node.value)
                tool = slot_receipts.BINDINGS["rea", operation]["tool"].encode()
                self.assertEqual([attempt[2]["response"] for attempt in slot_receipts.ATTEMPTS["rea", operation][6:]],
                                 [message.replace(tool, b"other_tool").decode(), message.rstrip(b"\n").decode()])
        self.assertEqual([attempt[2] for attempt in slot_receipts.ATTEMPTS["rust-anything", "record"][6:]],
                         [{"response": ["other-subcommand", "fixture-target"]}, {"argv": [""]}])
        self.assertEqual([attempt[2]["response"] for attempt in slot_receipts.ATTEMPTS["craft-anything", "record"][6:]],
                         [["other.tool", None], ["behaviour.record", "other_native_call"]])
        self.assertEqual(set(SHARED), {(slot, name) for slot, name in assignments()
                                       if slot_receipts.BINDINGS[slot, name]["kind"] != "cli_subcommand"})
        for slot, name in assignments():
            with self.subTest(slot=slot, operation=name):
                self.assertEqual(len(slot_receipts.ATTEMPTS[slot, name]), 8)
                self.assertEqual(tuple(attempt[0] for attempt in slot_receipts.ATTEMPTS[slot, name][6:]),
                                 SHARED.get((slot, name), ("carrier.subcommand", "carrier.argv")))
        framing = accepted("slot_host", "runtime", "binding.py")
        self.assertIn('json.dumps(request, separators=(",", ":")).encode("utf-8") + b"\\n"', framing)
        self.assertIn('"params": {"name": operation["tool"], "arguments": {}}}', framing)
        self.assertIn('return (operation["mini_tool"], operation.get("native_call"))', framing)

    def test_carriers_and_window_shape_match_the_accepted_case(self):
        # The carrier an operation frames is the message the accepted case expects its gate to ask the
        # transport for, one per operation in the case's own table.
        source = accepted("slot_host", "adapters", "rea", "tests", "test_q2_admission.py")
        *module, case, name = EXACT_TEST.rsplit(".", 2)
        # The case's table names its two byte literals. Only those three assignments are compiled, as the
        # case states them and with no builtins.
        literals = ("export", "compare", "assignments")
        nodes = [node for node in method(source, case, name).body if isinstance(node, ast.Assign)
                 and any(isinstance(target, ast.Name) and target.id in literals for target in node.targets)]
        scope = {"__builtins__": {}}
        exec(compile(ast.Module(body=nodes, type_ignores=[]), "<assignments>", "exec"), scope)
        table = scope["assignments"]
        self.assertEqual(set(table), set(slot_receipts.SLOTS))
        for slot, (transport, framing, operations) in table.items():
            declared = slot_receipts.SLOTS[slot]
            self.assertEqual((declared["transport"], declared["framing"]), (transport, framing))
            for operation, (kind, message) in operations.items():
                with self.subTest(slot=slot, operation=operation):
                    self.assertEqual(slot_receipts.BINDINGS[slot, operation]["kind"], kind)
                    self.assertEqual(slot_receipts.CARRIERS[slot, operation], framed(message))
        self.assertEqual(set(slot_receipts.CARRIERS), set(assignments()))
        # The fixture frames the subcommand, its typed target, the tools/call line, or the mini tool pair.
        framing = accepted("slot_host", "runtime", "binding.py")
        self.assertIn('return (*binding.argv_prefix, *operation["argv"], *tail)', framing)
        for slot in ("rust-anything", "craft-anything"):
            manifest = json.loads(accepted("slot_host", "adapters", slot, f"{slot}.slot.json"))
            self.assertEqual(manifest["transport"]["argv_prefix"], [])
        # The correct binding is the first round trip of every operation, and it reaches its transport.
        self.assertIn('result = round_trip("production_gates_absent")', source)
        self.assertIn("fake_transport.assert_called_once_with(transport, framing, kind, expected_message)", source)
        self.assertEqual(slot_receipts.CORRECT, slot_receipts.PRODUCTION_GATES_ABSENT)
        # A window is a closed record bound to its attempt. An operation carries its windows, the witness's
        # records and the aggregate.
        self.assertEqual(slot_receipts._WINDOW_KEYS, frozenset({
            "route", "adapter_id", "substitution", "wire", "carrier", "adverse", "events", "effect_dispatches"}))
        self.assertEqual(slot_receipts._OPERATION_KEYS, frozenset({
            "route", "binding", "parked", "window", "refusals", "observations", "starts"}))
        self.assertEqual(slot_receipts._WINDOW_BOUND, BOUND)

    def test_required_cases_exist_in_the_accepted_test_modules(self):
        for pinned in slot_receipts.CONTRACTS.values():
            *module, case, method = pinned["test"].split(".")
            source = COMPONENT.joinpath(*module).with_suffix(".py").read_text(encoding="utf-8")
            with self.subTest(test=method):
                self.assertRegex(source, rf"(?m)^class {case}\(")
                self.assertRegex(source, rf"(?m)^    def {method}\(")

    def test_owner_strings_are_verbatim_in_the_accepted_sources(self):
        sources = {
            "slot_host/runtime/live_park.py": (slot_receipts.PARKED,),
            "slot_host/runtime/conformance_authority.py": (slot_receipts.MAIN_DENY_REASON,),
            "slot_host/adapters/rea/admission.py": (slot_receipts.PRODUCTION_GATES_ABSENT, *LIVE_GATES),
            "slot_host/projections/mcp_lane.py": (slot_receipts.RETENTION_UNAVAILABLE,
                                                   slot_receipts.DIAGNOSTIC_PREFIX, slot_receipts.PREDICATE,
                                                   slot_receipts.RECORD, slot_receipts.INSPECT),
            "slot_host/projections/tests/test_projections.py": (slot_receipts.REQUEST_ID,),
            "slot_host/projections/tests/test_projected_refusal_readback.py": (
                slot_receipts.REQUEST_DIGEST, slot_receipts.DEFAULT_INSTALLATION,
                slot_receipts.TARGET_INSTALLATION),
            "slot_host/adapters/rea/tests/test_q2_admission.py": (*slot_receipts.IDENTITY_REFUSALS,
                                                                  *slot_receipts.STALE_REASONS),
        }
        for path, values in sources.items():
            source = accepted(*path.split("/"))
            for value in values:
                with self.subTest(path=path, value=value):
                    self.assertTrue(f'"{value}"' in source or f"'{value}'" in source, value)
        admission = accepted("slot_host", "adapters", "rea", "admission.py")
        self.assertRegex(admission, r'reason in \("exchange_generation_mismatch", "receipt_registry_mismatch", '
                                    r'"receipt_stale"\):')
        binding = accepted("slot_host", "adapters", "rea", "tests", "test_q2_admission.py")
        self.assertIn('["readback", "main", "launch"]', binding)
        # The transport swap and the invalid typed argv never reach the transport; the rest round-trip it.
        self.assertIn('round_trip("operation_transport_not_declared", wire=alternate, reaches_transport=False)',
                      binding)
        self.assertIn('round_trip("fixture_carrier_invalid", argv=[""], reaches_transport=False)', binding)
        self.assertEqual(slot_receipts.IDENTITY_REFUSALS["fixture_carrier_invalid"], ("declared", False))
        self.assertIn("launch_events = {", binding)
        # Each accepted test proves its witness with one os.exec control.
        self.assertIn('self.assertEqual(attempts, ["os.exec"])', binding)
        self.assertIn("self.assertEqual(started, ['os.exec'])",
                      accepted("slot_host", "projections", "tests", "test_projected_refusal_readback.py"))
        self.assertEqual(slot_receipts.WITNESS_CONTROL, ["os.exec"])
        # The parked request is slot rea's at local-2, and its readback inspects that slot at local-2.
        public = accepted("slot_host", "projections", "tests", "test_projections.py")
        readback = accepted("slot_host", "projections", "tests", "test_projected_refusal_readback.py")
        self.assertIn("def minimal_manifest(slot_id='rea', modes=None, *, registry=None):", public)
        self.assertIn("payload={'slot_id': self.manifest['slot_id'],", readback)
        self.assertIn("'installation_ref': 'local-2', 'operation_id': 'record'}", readback)
        self.assertIn("'installation_ref': 'local-2'})", readback)
        self.assertIn("expected = digest(self.normalize(control_envelope(self.manifest, SLOT_INSPECT, action['arguments'],", readback)
        self.assertIn("self.assertEqual((reply['request_id'], reply['effective_request_sha256']),", readback)
        self.assertIn("(action['arguments']['request_id'], expected))", readback)
        lane = accepted("slot_host", "projections", "mcp_lane.py")
        # The projector itself refuses an inspect reply that does not name its request's normalized digest.
        self.assertIn("if reply.get('effective_request_sha256') != digest(normalized):", lane)
        self.assertIn("'rea.slot.project refusal: '", lane)
        self.assertIn("'Local-open retention is unavailable. Check the Tools Unix service and REA_RETENTION_SRC.'", lane)
        self.assertIn("'automatic_retry': False", lane)
        self.assertIn("'max_readbacks': 1", lane)
        self.assertIn("'readback_timeout_ms': 5000", lane)
        self.assertEqual(slot_receipts.RETRY, {"predicate": "local_open_retention_ready", "automatic_retry": False,
                                              "max_readbacks": 1, "readback_timeout_ms": 5000})

    def test_pinned_commits_and_cases_are_the_accepted_ones(self):
        # Full object ids of the two commits the unit names by their nine-character prefixes.
        self.assertEqual({name: pinned["commit"] for name, pinned in slot_receipts.CONTRACTS.items()}, {
            EXACT: "96368d1848a38cdb750440e4e114b63304779f89",
            READBACK: "0962741af8f68628f0466c98a08a525d2d8144bb"})
        self.assertEqual({name: pinned["test"] for name, pinned in slot_receipts.CONTRACTS.items()}, {
            EXACT: "slot_host.adapters.rea.tests.test_q2_admission.Q2AdmissionTests."
                   "test_every_manifest_operation_reaches_main_gate_and_refuses_substitutions",
            READBACK: "slot_host.projections.tests.test_projected_refusal_readback.ProjectedRefusalReadbackTests."
                      "test_cli_and_mcp_reproduce_one_parked_refusal_its_reason_and_zero_starts"})

    def test_cli_exits_match_the_carrier_contract(self):
        projections = accepted("contracts", "manifest", "PROJECTIONS.md")
        self.assertEqual(slot_receipts.CLI_EXIT, {"LIVE_EXECUTION_PARKED": 16, "OK": 0})
        self.assertIn("`AVAILABILITY_PARKED`, `LIVE_EXECUTION_PARKED` |", projections)
        self.assertRegex(projections, r"\| `16` \| `PROFILE_NOT_ADMITTED`")
        self.assertIn("exit `0`", projections)

    def test_report_shape_matches_the_accepted_runner(self):
        # The eighteen keys run.py prints since started_ids entered its report.
        keys = {"status", "reason", "reasons", "discover", "modules", "assigned", "tests_run", "passed",
                "skipped", "skip_reasons", "errors", "failures", "expected_failures", "unexpected_successes",
                "assigned_ids", "started_ids", "missing_ids", "unexpected_ids"}
        self.assertEqual(slot_receipts._REPORT_KEYS, frozenset(keys))
        source = accepted("slot_host", "retention_fixture", "run.py")
        for key in sorted(keys):
            with self.subTest(key=key):
                self.assertIn(f'"{key}"', source)
        self.assertIn('"required": (', source)
        self.assertIn("json.dumps(report)", source)


class AcceptedExactBindingCaseTests(unittest.TestCase):
    """The attempt table is what the accepted case at 96368d184 does, measured by running that one case."""

    def test_every_attempt_is_one_round_trip_of_the_accepted_case(self):
        # The default run executes once under this module's instruments: it reads its manifests and fakes
        # every transport, so no slot, retention or discovery command runs, and nothing is written into the
        # accepted tree.
        rounds = [(trip["slot"], trip["operation"], trip["result"]["reason"], trip["wire"], trip["asked"] != [],
                   trip["echo"] if trip["asked"] else trip["argv"], trip["inputs"])
                  for trip in observed()["rounds"]]
        # Nine round trips for each of the nine operations.
        self.assertEqual(len(rounds), 81)
        for (slot, name), attempts in slot_receipts.ATTEMPTS.items():
            with self.subTest(slot=slot, operation=name):
                own = [row for row in rounds if row[:2] == (slot, name)]
                self.assertEqual(len(own), 1 + len(attempts))
                correct, *substituted = own
                declared = slot_receipts.SLOTS[slot]
                self.assertEqual(correct[2:5], ("production_gates_absent", declared["transport"], True))
                for row, (substitution, reason, adverse) in zip(substituted, attempts):
                    wire, reached = slot_receipts.IDENTITY_REFUSALS[reason]
                    self.assertEqual((row[2], row[3], row[4]),
                                     (reason, declared["transport" if wire == "declared" else "alternate"], reached),
                                     substitution)
                    offered, inputs = row[5], row[6]
                    if "response" in adverse:
                        # The transport echoes bytes for an mcp_tool carrier and a pair otherwise.
                        self.assertEqual(offered.decode() if type(offered) is bytes else list(offered),
                                         adverse["response"], substitution)
                    elif "argv" in adverse:
                        self.assertEqual(offered, adverse["argv"])
                    elif "wire" in adverse:
                        self.assertEqual(row[3], adverse["wire"])
                    else:
                        # An identity substitution leaves the carrier alone and changes the inputs it names.
                        self.assertEqual(offered, correct[5], substitution)
                        unchanged = correct[6]
                        if "binding" in adverse:
                            self.assertNotEqual(inputs["binding"], unchanged["binding"])
                            self.assertEqual(inputs["binding"].installation_ref,
                                             adverse["binding"]["installation_ref"])
                        if "owner" in adverse:
                            self.assertIs(inputs["owner"].binding, inputs["binding"])
                            self.assertEqual(inputs["owner"].binding.installation_ref,
                                             adverse["owner"]["binding"]["installation_ref"])
                        else:
                            self.assertEqual(inputs["owner"], unchanged["owner"])
                        if "inspector" in adverse:
                            self.assertIsNot(inputs["inspector"], unchanged["owner"].inspector)
                            self.assertEqual(inputs["inspector"].principal, unchanged["owner"].inspector.principal)
                        if "now" in adverse:
                            self.assertEqual(inputs["now"], inputs["conformance"].expires_at)
                        if "readback" in adverse:
                            index = inputs["readback"].index
                            self.assertEqual([key for key in index if index[key] != unchanged["readback"].index[key]],
                                             ["operation"])
                            self.assertEqual(index["operation"], adverse["readback"]["index"]["operation"])

    def test_observing_leaves_the_accepted_gate_as_it_was(self):
        # The records this module wraps the gate's stages in are gone once the case has run.
        observed()
        from slot_host.adapters.rea import admission
        gates = admission.AdmissionGate
        self.assertEqual(gates.preflight_fixture.__qualname__, "AdmissionGate.preflight_fixture")
        self.assertEqual(gates.__dict__["_production_park"].__name__, "_production_park")
        self.assertIsInstance(gates.__dict__["_matches_readback"], staticmethod)
        self.assertEqual(gates.__dict__["_matches_readback"].__func__.__name__, "_matches_readback")
        self.assertEqual(admission.live_admission.__module__, "slot_host.runtime.live_park")


class AcceptedReadbackFixtureTests(unittest.TestCase):
    """The parked request, its slot and its readback are what the accepted fixture itself normalizes."""

    def test_readback_digests_are_the_accepted_normalization(self):
        # Only the accepted fixture's normalization runs: it reads its schemas and builds no
        # projector, dispatch or carrier, so no slot or retention command runs, and nothing is
        # written into the accepted tree.
        sys.dont_write_bytecode = True
        if str(COMPONENT) not in sys.path:
            sys.path.insert(0, str(COMPONENT))
        from slot_host.projections import control_envelope
        from slot_host.projections.schema import digest
        from slot_host.projections.tests import test_projected_refusal_readback as fixture

        case = fixture.ProjectedRefusalReadbackTests(READBACK_TEST.rsplit(".", 1)[-1])
        case.setUp()
        try:
            context = fixture.CONTEXT
            # The parked request names the slot, the installation and the operation the reader pins.
            self.assertEqual(case.manifest["slot_id"], slot_receipts.READBACK_SLOT)
            self.assertEqual(case.record_args, {
                "request_id": slot_receipts.REQUEST_ID,
                "payload": {"slot_id": slot_receipts.READBACK_SLOT,
                            "installation_ref": slot_receipts.TARGET_INSTALLATION, "operation_id": "record"}})
            record = case.normalize(case.envelope)
            self.assertEqual(digest(record), slot_receipts.REQUEST_DIGEST)
            self.assertEqual(fixture.PARKED_REQUEST_DIGEST, slot_receipts.REQUEST_DIGEST)
            self.assertEqual((digest(case.envelope), fixture.PARKED_ENVELOPE_DIGEST), (ENVELOPE_DIGEST,) * 2)
            # The published readback inspects that slot at that installation under the record digest.
            action = {"request_id": slot_receipts.READBACK_ID, "slot_id": slot_receipts.READBACK_SLOT,
                      "installation_ref": slot_receipts.TARGET_INSTALLATION}
            self.assertEqual(action, {"request_id": f"readback:{digest(record)}",
                                      "slot_id": record["arguments"]["payload"]["slot_id"],
                                      "installation_ref": "local-2"})
            envelope = control_envelope(case.manifest, slot_receipts.INSPECT, action, context=context)
            inspect = case.normalize(envelope)
            self.assertEqual(inspect, {
                "route_id": slot_receipts.INSPECT, "request_id": slot_receipts.READBACK_ID, "dry_run": False,
                "policy_sha256": case.bundle["policy_sha256"], "manifest_digest": None,
                "arguments": {"slot_id": slot_receipts.READBACK_SLOT,
                              "installation_ref": slot_receipts.TARGET_INSTALLATION}})
            self.assertEqual((digest(inspect), slot_receipts.INSPECT_DIGEST, INSPECT_DIGEST), (INSPECT_DIGEST,) * 3)
            self.assertEqual(digest(envelope), INSPECT_ENVELOPE_DIGEST)
            # The pin belongs to this request alone: the default installation and another attempt
            # each normalize to another digest, and so does the record request's carrier.
            for change in ({"installation_ref": "local-1"}, {"request_id": "readback:" + "f" * 64}):
                with self.subTest(change=change):
                    other = case.normalize(control_envelope(case.manifest, slot_receipts.INSPECT,
                                                            {**action, **change}, context=context))
                    self.assertNotEqual(digest(other), slot_receipts.INSPECT_DIGEST)
            self.assertNotEqual(slot_receipts.REQUEST_DIGEST, slot_receipts.INSPECT_DIGEST)
            self.assertNotEqual(INSPECT_ENVELOPE_DIGEST, slot_receipts.INSPECT_DIGEST)
            # The record digest binds that slot, that installation and that operation: the same
            # request id naming another slot, the default installation or another operation does
            # not carry it.
            for change in ({"slot_id": "beta"}, {"installation_ref": "local-1"}, {"operation_id": "replay"}):
                with self.subTest(record=change):
                    payload = {**case.record_args["payload"], **change}
                    other = case.normalize(control_envelope(case.manifest, slot_receipts.RECORD,
                                                            case.args(payload=payload), context=context))
                    self.assertNotEqual(digest(other), slot_receipts.REQUEST_DIGEST)
                    self.assertEqual(other["request_id"], slot_receipts.REQUEST_ID)
        finally:
            case.doCleanups()


if __name__ == "__main__":
    unittest.main()
