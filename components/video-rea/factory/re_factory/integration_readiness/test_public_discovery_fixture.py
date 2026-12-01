# SPDX-License-Identifier: AGPL-3.0-only
"""Exercise the public slot receipt join entirely in memory."""

from contextlib import redirect_stderr
from copy import deepcopy
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
from secrets import token_hex
import sys
import unittest
from unittest.mock import patch

if __package__:
    from . import slot_receipts as receipts
    from .test_runtime_trace import FakeTracer
    from . import test_slot_receipts as accepted
else:
    import slot_receipts as receipts
    from test_runtime_trace import FakeTracer
    import test_slot_receipts as accepted


# git rev-parse d6501fa33^{tree}. This fixture does not consult the current checkout.
TREE = "1e3e12c8bd9f3485641ec4559365c1daadcc4cf0"
FOREIGN_TREE = "0" * 40
CARRIER = "fixture-contracts"
DISCOVERY = "fixture-runtime-discovery"
# The same tree and selection captured again, in memory and under its own run ID.
SECOND = "fixture-second-discovery"
ROOT = "slot_host/runtime"
RUNTIME_CASE = ("slot_host.runtime.tests.test_owner_handoff.U12Handoff"
                ".test_fixture_tape_dependence_offline")
PENDING_CASE = ("slot_host.runtime.tests.test_owner_handoff.U12Handoff"
                ".test_live_retention_readback_owner_pending")
PENDING_REASON = "owner-pending: T01"
EXACT = "SLOT_EXACT_BINDING_B2"
READBACK = "SLOT_REFUSAL_READBACK_B2"
RUNTIME_ACTIONS = (
    (b"/fixture/load-\xc3", (b"load", b"fixture-tape")),
    (b"/fixture/reopen", (b"reopen", b"fixture-tape")),
)
# Policy digest of the accepted projection fixture's normalized requests.
PROJECTION_POLICY = "0da3feab75930d86b0503ea5943fd7b104f0af4966b328d2d204debdabfa5892"


def digest(value):
    return sha256(value.encode("utf-8") if isinstance(value, str) else value).hexdigest()


class FakeEffects:
    """The fake process and effect sink and its observable counters."""

    def __init__(self):
        self.launches = []
        self.dispatches = []

    def start(self, event):
        self.launches.append(event)

    def mark(self):
        return len(self.launches), len(self.dispatches)

    def window(self, start):
        launches, dispatches = start
        return {"events": self.launches[launches:],
                "effect_dispatches": len(self.dispatches) - dispatches}


class FakeObserver:
    """Retain slot inputs and effect deltas before receipt assembly."""

    def __init__(self, effects):
        self.effects = effects
        self.windows = []

    def attempt(self, offered, dispatch):
        window = deepcopy(offered)
        start = self.effects.mark()
        result = dispatch()
        self.windows.append({"window": {**window, **self.effects.window(start)}, "nonce": token_hex(32)})
        return result

    def retain(self, binding):
        records = [{**binding, **entry} for entry in self.windows]
        return records, [digest(accepted.canonical(record)) for record in records]

    def close(self, binding):
        control = FakeEffects()
        control.start("os.exec")
        return {
            **binding, **self.effects.window((0, 0)),
            "process_starts": len(self.effects.launches), "control": control.launches,
        }


class FakeSlots:
    def __init__(self, effects, observer):
        self.effects = effects
        self.observer = observer
        self.transported = []
        self.projected = []
        self.installations = {
            ref: {"slot_id": "rea", "manifest_digest": accepted.MANIFEST_DIGEST}
            for ref in ("local-1", "local-2")
        }
        self.retained_refusals = {}

    def transport(self, offered):
        self.transported.append(deepcopy(offered))
        return offered["adverse"].get("response", offered["carrier"])

    def identity_refusal(self, operation, adverse):
        installed_binding = {"installation_ref": "fixture:installed"}
        inspector = "fixture:inspector"
        receipt = {"binding": installed_binding, "expires_at": 1}
        retained = {"index": {"operation": operation}}
        binding = adverse.get("binding", installed_binding)
        owner = adverse.get("owner", {"binding": installed_binding})
        now = receipt["expires_at"] if adverse.get("now") == "expires_at" else 0
        if binding != owner["binding"]:
            return "owner_binding_mismatch"
        if adverse.get("inspector", inspector) != inspector:
            return "inspector_mismatch"
        if binding != receipt["binding"]:
            return "receipt_mismatch"
        if now >= receipt["expires_at"]:
            return "receipt_stale"
        if adverse.get("readback", retained) != retained:
            return "retained_readback_mismatch"
        return "production_gates_absent"

    def attempt(self, offered):
        start = self.effects.mark()
        transport_count = len(self.transported)
        slot, operation = offered["route"].split(".")[1:]
        if offered["wire"] != receipts.SLOTS[slot]["transport"]:
            reason = "operation_transport_not_declared"
        elif offered["adverse"].get("argv") == [""]:
            reason = "fixture_carrier_invalid"
        elif self.transport(offered) != offered["carrier"]:
            reason = "fixture_carrier_mismatch"
        else:
            reason = self.identity_refusal(operation, offered["adverse"])
        parked = {
            **accepted.envelope_head(TREE)["live"],
            "reason": reason,
        }
        if not offered["adverse"]:
            parked.update(
                stages=["readback", "main", "launch"],
                main_enrolment={
                    "slot_id": slot, "operation_id": operation, "adapter_id": offered["adapter_id"],
                    "transport": offered["wire"], "status": "AUSENTE", "reason": receipts.MAIN_DENY_REASON,
                },
                live_gates=dict.fromkeys(accepted.LIVE_GATES, "AUSENTE"),
            )
        else:
            status, rc = ("STALE", 4) if reason == "receipt_stale" else (None, None)
            parked.update(
                status=status, rc=rc, wire=offered["wire"], adverse=deepcopy(offered["adverse"]),
                substitution=offered["substitution"], transport_reached=len(self.transported) > transport_count,
            )
        return parked, {**deepcopy(offered), **self.effects.window(start)}

    def exact_binding(self):
        slots = {}
        for slot, spec in receipts.SLOTS.items():
            operations = {}
            slots[slot] = {"transport": spec["transport"], "framing": spec["framing"],
                           "adapter_id": spec["adapter_id"], "status": "not_installed",
                           "operations": operations}
            for operation in receipts.OPERATIONS:
                start = self.effects.mark()
                route = f"ext.{slot}.{operation}"
                binding = receipts.BINDINGS[slot, operation]
                windows, refusals = [], []
                for name, _, adverse in ((receipts.CORRECT, receipts.CORRECT, {}),
                                         *receipts.ATTEMPTS[slot, operation]):
                    offered = {
                        "route": route, "adapter_id": spec["adapter_id"], "substitution": name,
                        "wire": adverse.get("wire", spec["transport"]),
                        "carrier": deepcopy(receipts.CARRIERS[slot, operation]), "adverse": deepcopy(adverse),
                    }
                    result, window = self.observer.attempt(offered, lambda: self.attempt(offered))
                    windows.append(window)
                    if name == receipts.CORRECT:
                        parked = result
                    else:
                        refusals.append({**result, "window": window})
                operations[operation] = {
                    "route": route, "binding": deepcopy(binding), "parked": parked, "window": windows[0],
                    "refusals": refusals, "observations": deepcopy(windows),
                    "starts": {"windows": len(windows), **self.effects.window(start)},
                }
        return {"slots": slots}

    @staticmethod
    def projection_request(route, request_id, arguments):
        return {"route_id": route, "request_id": request_id, "arguments": arguments,
                "dry_run": False, "policy_sha256": PROJECTION_POLICY, "manifest_digest": None}

    def record(self, request, origin):
        payload = request["arguments"]["payload"]
        target = payload["installation_ref"]
        slot = self.installations[target]["slot_id"]
        if payload["slot_id"] != slot or payload["operation_id"] != "record":
            raise AssertionError(f"unexpected fixture record request: {request!r}")
        effective = digest(accepted.canonical(request))
        readback_id = f"readback:{effective}"
        diagnostic = {
            "code": receipts.PARKED, "request_id": request["request_id"], "route_id": request["route_id"],
            "request_sha256": effective, "reply_schema_sha256": accepted.SCHEMA_DIGEST,
            "exchange_generation": None, "failed_predicate": receipts.PREDICATE,
            "next_action": {
                "route_id": receipts.INSPECT,
                "arguments": {"request_id": readback_id, "slot_id": slot, "installation_ref": target},
            },
            "retry_condition": dict(receipts.RETRY),
        }
        self.retained_refusals[readback_id] = diagnostic
        notes = [receipts.RETENTION_UNAVAILABLE]
        if origin == "local":
            notes.append(receipts.DIAGNOSTIC_PREFIX + accepted.canonical(diagnostic))
        return accepted.reply(request["request_id"], receipts.PARKED, False, {}, effective, notes)

    def inspect(self, request):
        retained = self.retained_refusals[request["request_id"]]
        arguments = request["arguments"]
        target = arguments["installation_ref"]
        slot = self.installations[target]
        if arguments["slot_id"] != slot["slot_id"] or request["route_id"] != retained["next_action"]["route_id"]:
            raise AssertionError(f"unexpected fixture inspect request: {request!r}")
        result = {
            "kind": "host_result", "outside_capsule": True,
            "payload": {"slot": dict(slot), "installation_refs": list(self.installations),
                        "selected_installation_ref": target, "conformance_receipt_ref": None,
                        "unresolved_conformance_refs": []},
        }
        return accepted.reply(request["request_id"], "OK", True, result,
                              digest(accepted.canonical(request)), [])

    def project(self, request, origin, face):
        self.projected.append((deepcopy(request), origin, face))
        if request["route_id"] == receipts.RECORD:
            reply = self.record(request, origin)
        elif request["route_id"] == receipts.INSPECT:
            reply = self.inspect(request)
        else:
            raise AssertionError(f"unexpected fixture projection route: {request['route_id']!r}")
        text = accepted.canonical(reply)
        if face == "json":
            return {"reply": reply}
        if face == "cli":
            delivery = {"exit": receipts.CLI_EXIT[reply["code"]], "stdout": text + "\n",
                        "stderr": "".join(f"{note}\n" for note in reply["not_verified"])}
        elif face == "mcp":
            delivery = {"is_error": not reply["ok"], "text": text}
        else:
            raise AssertionError(f"unexpected fixture projection face: {face!r}")
        return {"reply": reply, "delivery": delivery}

    def refusal_readback(self, *, inspect_installation=None):
        start = self.effects.mark()
        count = len(self.projected)
        payload = {"slot_id": "rea", "installation_ref": "local-2", "operation_id": "record"}
        record = self.projection_request(receipts.RECORD, receipts.REQUEST_ID, {"payload": payload})
        origins = {origin: {"faces": {face: self.project(record, origin, face) for face in receipts.FACES}}
                   for origin in receipts.ORIGINS}
        effective = origins["local"]["faces"]["json"]["reply"]["effective_request_sha256"]
        action = self.retained_refusals[f"readback:{effective}"]["next_action"]
        arguments = dict(action["arguments"])
        readback_id = arguments.pop("request_id")
        if inspect_installation is not None:
            arguments["installation_ref"] = inspect_installation
        inspect = self.projection_request(action["route_id"], readback_id, arguments)
        faces = {face: self.project(inspect, None, face) for face in receipts.READBACK_FACES}
        return {"slot_id": payload["slot_id"], "route": record["route_id"], "request_id": record["request_id"],
                "installations": list(self.installations), "default_installation": next(iter(self.installations)),
                "target_installation": payload["installation_ref"], "reason": receipts.RETENTION_UNAVAILABLE,
                "origins": origins, "readback": {"route": inspect["route_id"], "faces": faces},
                "starts": {"windows": len(self.projected) - count, **self.effects.window(start)}}


class FakeDispatcher:
    """Observe fake execution calls at the dispatch boundary and frame what arrived."""

    def __init__(self):
        self.launched = []

    def dispatch(self, pathname, argv, action, *arguments):
        self.launched.append((pathname, tuple(argv)))
        return action(*arguments)

    def capture(self, binding):
        raw = FakeTracer(self.launched).raw
        return {"scope": "offline_fixture", "tree": binding["tree"], "run_id": binding["run_id"],
                "report_sha256": binding["report_sha256"], "tracer_exit": 0,
                "raw_sha256": digest(raw), "raw": raw}


class FakeRunner:
    class Case(unittest.FunctionTestCase):
        def __init__(self, identity, action):
            super().__init__(action)
            self.identity = identity

        def id(self):
            return self.identity

    def __init__(self, runner, run_id):
        self.runner = runner
        self.run_id = run_id
        self.effects = FakeEffects()
        self.observer = FakeObserver(self.effects)
        self.slots = FakeSlots(self.effects, self.observer)
        self.dispatcher = FakeDispatcher()
        self.dispatches = []
        self.contracts = {}
        self.tape = []

    def dispatch(self, path, argv, action, *arguments):
        self.dispatches.append((path, argv))
        return self.dispatcher.dispatch(path, argv, action, *arguments)

    def execute(self, argv):
        actual_argv = list(argv)
        report = self.dispatch(b"/fixture/python3", tuple(arg.encode() for arg in argv),
                               self.run, actual_argv)
        line = json.dumps(report) + "\n"
        capture = {"tree": TREE, "run_id": self.run_id, "argv": actual_argv, "report": line,
                   "rc": int(report["status"] != "PASS"), "assigned_ids": list(self.assigned)}
        binding = {"tree": TREE, "run_id": self.run_id, "command_sha256": digest(" ".join(actual_argv)),
                   "report_sha256": digest(line)}
        start = self.observer.close(binding)
        trace = {"trace": self.dispatcher.capture(binding), "dispatches": list(self.dispatches)}
        windows, seals = self.observer.retain(binding)
        run = {**binding, "command": " ".join(actual_argv), "report": line, "rc": capture["rc"],
               "zero_start": deepcopy(start), "contracts": self.contracts}
        return run, capture, start, trace, windows, seals

    def run(self, argv):
        selection = argv[5:]
        if selection == ["--discover", ROOT]:
            modules, root = [], ROOT
            cases = [(RUNTIME_CASE, self.runtime_case), (PENDING_CASE, self.owner_pending)]
        elif selection == [accepted.EXACT_MODULE, accepted.READBACK_MODULE]:
            modules, root = selection, None
            cases = [(accepted.EXACT_TEST, self.exact_binding), (accepted.READBACK_TEST, self.refusal_readback)]
        else:
            raise AssertionError(f"unexpected fixture argv: {argv!r}")
        suite = unittest.TestSuite(self.Case(identity, action) for identity, action in cases)
        self.assigned = tuple(case.id() for case in suite)
        with redirect_stderr(StringIO()):
            return self.runner._execute_suite(suite, list(self.assigned), modules, root)

    def exact_binding(self):
        self.contracts[EXACT] = self.slots.exact_binding()

    def refusal_readback(self):
        self.contracts[READBACK] = self.slots.refusal_readback()

    def runtime_case(self):
        path, argv = RUNTIME_ACTIONS[0]
        self.dispatch(path, argv, self.tape.append, argv[-1])
        path, argv = RUNTIME_ACTIONS[1]
        reopened = self.dispatch(path, argv, self.tape.pop)
        if reopened != argv[-1]:
            raise AssertionError(f"wrong fixture tape: {reopened!r}")

    @staticmethod
    def owner_pending():
        raise unittest.SkipTest(PENDING_REASON)


class PublicDiscoveryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Only the accepted report accounting is reused. Modules are represented
        # by in-memory test cases and no discovery or adapter entry point runs.
        component = str(Path(__file__).resolve().parents[3])
        sys.path.insert(0, component)
        try:
            from slot_host.retention_fixture import run as runner
        finally:
            sys.path.remove(component)
        cls.runner = runner
        carrier, capture, start, _, windows, seals = FakeRunner(runner, CARRIER).execute(
            accepted.runner_argv(accepted.EXACT_MODULE, accepted.READBACK_MODULE))
        runtime, runtime_capture, runtime_start, trace, _, _ = FakeRunner(runner, DISCOVERY).execute(
            accepted.runner_argv(discover=ROOT))
        cls.document = {**accepted.envelope_head(TREE), "runs": [carrier, runtime]}
        cls.evidence = {
            "expected_tree": TREE, "runner_captures": [capture, runtime_capture],
            "start_witnesses": {CARRIER: start, DISCOVERY: runtime_start},
            "discovery_witnesses": {DISCOVERY: trace}, "observations": windows, "observation_seals": seals,
        }

    def verify(self, document=None, **overrides):
        return receipts.verify(json.dumps(self.document if document is None else document),
                               **{**self.evidence, **overrides})

    def assertHeld(self, reason, document=None, contracts=(), **overrides):
        verdict = self.verify(document, **overrides)
        self.assertEqual(verdict["status"], "HOLD", verdict)
        self.assertIn(reason, verdict["reasons"], verdict)
        self.assertEqual(verdict["contracts"], list(contracts), verdict)
        return verdict

    def claims(self):
        """Every claimed window of the join: its route, substitution, receipt window and claim path."""
        exact = self.document["runs"][0]["contracts"][EXACT]
        for slot, record in exact["slots"].items():
            for operation, carried in record["operations"].items():
                route = f"ext.{slot}.{operation}"
                at = f"runs[0].contracts.{EXACT}.slots.{slot}.operations.{operation}"
                yield route, carried["window"]["substitution"], carried["window"], f"{at}.window"
                for index, refusal in enumerate(carried["refusals"]):
                    yield route, refusal["substitution"], refusal["window"], f"{at}.refusals[{index}].window"

    def retained_index(self, route, substitution):
        """The position of the genuine observer record of one claimed window."""
        return next(index for index, row in enumerate(self.evidence["observations"])
                    if (row["window"]["route"], row["window"]["substitution"]) == (route, substitution))

    def receipt_copy(self, route, substitution, run=0):
        """An unsealed record assembled entirely from the envelope: a run's binding and a receipt window."""
        window, _ = next(claim[2:] for claim in self.claims() if claim[:2] == (route, substitution))
        binding = self.document["runs"][run]
        return {**{name: binding[name] for name in ("tree", "run_id", "command_sha256", "report_sha256")},
                "window": deepcopy(window)}

    def test_public_join_preserves_assignments_starts_skip_and_credit(self):
        with patch.object(receipts, "verify_trace", wraps=receipts.verify_trace) as trace_verifier:
            self.assertEqual(self.verify(), {"status": "OK", "tree": TREE, "contracts": [EXACT, READBACK],
                                             "reasons": [], "findings": []})
        carrier, discovery = self.document["runs"]
        trace = self.evidence["discovery_witnesses"][DISCOVERY]
        trace_verifier.assert_called_once_with(trace["trace"], binding=discovery, expected=trace["dispatches"])
        self.assertEqual(list(carrier["contracts"]), [EXACT, READBACK])
        self.assertEqual(carrier["contracts"][READBACK], accepted.refusal_readback())
        self.assertEqual(discovery["contracts"], {})
        carrier_report = json.loads(carrier["report"])
        self.assertEqual(carrier_report["assigned_ids"], [accepted.EXACT_TEST, accepted.READBACK_TEST])
        self.assertEqual(carrier_report["started_ids"], carrier_report["assigned_ids"])
        self.assertEqual(len(self.evidence["observations"]), 81)
        result = json.loads(discovery["report"])
        self.assertEqual(result["modules"], [])
        self.assertEqual(result["discover"], ROOT)
        self.assertEqual(result["assigned_ids"], [RUNTIME_CASE, PENDING_CASE])
        self.assertEqual(result["started_ids"], result["assigned_ids"])
        self.assertEqual(result["skip_reasons"], [{"id": PENDING_CASE, "reason": PENDING_REASON,
                                                  "required": False}])
        self.assertEqual((result["passed"], result["skipped"]), (1, 1))
        capture = self.evidence["runner_captures"][1]
        self.assertEqual(capture["assigned_ids"], result["assigned_ids"])
        for run in (carrier, discovery):
            start = self.evidence["start_witnesses"][run["run_id"]]
            self.assertIsNot(start, run["zero_start"])
            self.assertEqual((start["process_starts"], start["effect_dispatches"], start["events"]), (0, 0, []))
        dispatches = self.evidence["discovery_witnesses"][DISCOVERY]["dispatches"]
        self.assertEqual(dispatches[1:], list(RUNTIME_ACTIONS))

    def test_withholding_only_discovery_witness_holds(self):
        verdict = self.assertHeld("DISCOVERY_WITNESS_ABSENT", discovery_witnesses={})
        self.assertEqual(verdict["reasons"], ["DISCOVERY_WITNESS_ABSENT"])

    def test_resealed_report_outside_observed_argv_holds(self):
        document = deepcopy(self.document)
        discovery = document["runs"][1]
        report = json.loads(discovery["report"])
        report["discover"] = "."
        discovery["report"] = json.dumps(report) + "\n"
        discovery["report_sha256"] = digest(discovery["report"])
        discovery["zero_start"]["report_sha256"] = discovery["report_sha256"]
        verdict = self.assertHeld("COMMAND_REPORT_SELECTION", document)
        self.assertIn("RUNNER_TERMINAL", verdict["reasons"])

    def test_discovery_cannot_carry_or_take_credit_for_either_contract(self):
        for contract in (EXACT, READBACK):
            for move in (True, False):
                with self.subTest(contract=contract, move=move):
                    document = deepcopy(self.document)
                    carrier, discovery = (run["contracts"] for run in document["runs"])
                    discovery[contract] = carrier.pop(contract) if move else deepcopy(carrier[contract])
                    self.assertHeld("DISCOVERY_CONTRACT_CARRIER", document)

    def test_foreign_or_absent_tree_pin_holds_without_credit(self):
        self.assertHeld("TREE_MISMATCH", expected_tree=FOREIGN_TREE)
        self.assertHeld("DISCOVERY_TREE_PIN_ABSENT", expected_tree=None)

    def test_receipt_window_copy_cannot_replace_a_withheld_observation(self):
        observations = deepcopy(self.evidence["observations"])
        selected = next(i for i, row in enumerate(observations)
                        if (row["window"]["route"], row["window"]["substitution"]) ==
                        ("ext.rea.record", "carrier.tool"))
        withheld = observations.pop(selected)
        carrier = self.document["runs"][0]
        exact = carrier["contracts"][EXACT]
        operation = exact["slots"]["rea"]["operations"]["record"]
        copied = next(row for row in operation["observations"] if row["substitution"] == "carrier.tool")
        self.assertIsNot(withheld["window"], copied)
        self.assertEqual(withheld["window"], copied)
        self.assertHeld("WINDOW_UNOBSERVED", observations=observations, contracts=(READBACK,))
        copy_record = {key: carrier[key] for key in ("tree", "run_id", "command_sha256", "report_sha256")}
        copy_record["window"] = deepcopy(copied)
        verdict = self.assertHeld("WINDOW_UNOBSERVED", observations=[*observations, copy_record],
                                  contracts=(READBACK,))
        self.assertEqual(verdict["reasons"], ["WINDOW_UNOBSERVED"])
        # Another genuine observer record cannot be made to stand for the missing one
        # by relabeling its slot and substitution.
        duplicate = deepcopy(observations[0])
        duplicate["window"].update(route=copied["route"], substitution=copied["substitution"])
        verdict = self.assertHeld("WINDOW_BINDING", observations=[*observations, duplicate], contracts=(READBACK,))
        self.assertIn("WINDOW_UNOBSERVED", verdict["reasons"])
        copy_record["nonce"] = duplicate["nonce"]
        verdict = self.assertHeld("WINDOW_BINDING", observations=[*observations, copy_record], contracts=(READBACK,))
        self.assertIn("WINDOW_UNOBSERVED", verdict["reasons"])
        self.assertHeld("WINDOW_UNOBSERVED", observation_seals=None, contracts=(READBACK,))
        restored = self.verify(observations=[*observations, withheld])
        self.assertEqual((restored["status"], restored["contracts"]), ("OK", [EXACT, READBACK]))
        self.assertHeld("DISCOVERY_WITNESS_ABSENT", discovery_witnesses={},
                        observations=[*observations, withheld])

    def test_unsealed_duplicate_beside_every_genuine_record_holds(self):
        # Every supplied record is accounted for. With all 81 genuine records present, one more without
        # the observer's nonce stands twice wherever it is supplied, and exact binding loses its credit.
        genuine = list(self.evidence["observations"])
        self.assertEqual(self.verify(observations=genuine)["contracts"], [EXACT, READBACK])
        self.assertEqual(len(list(self.claims())), len(genuine))
        for route, substitution, _, _ in self.claims():
            with self.subTest(route=route, substitution=substitution):
                retained = genuine[self.retained_index(route, substitution)]
                unsealed = {name: value for name, value in retained.items() if name != "nonce"}
                self.assertEqual(unsealed, self.receipt_copy(route, substitution))
                for supplied, at in (([*genuine, unsealed], f"observations[{len(genuine)}]"),
                                     ([unsealed, *genuine], "observations[0]")):
                    verdict = self.assertHeld("WINDOW_REPLAYED", observations=supplied, contracts=(READBACK,))
                    self.assertEqual(verdict["reasons"], ["WINDOW_REPLAYED"], verdict)
                    self.assertEqual(verdict["findings"], [{"code": "WINDOW_REPLAYED", "path": at}], verdict)
        # Two copies of one window repeat each other as well.
        copy = self.receipt_copy("ext.rea.record", "carrier.tool")
        verdict = self.assertHeld("WINDOW_REPLAYED", observations=[*genuine, copy, dict(copy)],
                                  contracts=(READBACK,))
        self.assertEqual(verdict["reasons"], ["WINDOW_REPLAYED"], verdict)
        self.assertEqual(verdict["findings"], [{"code": "WINDOW_REPLAYED", "path": "observations[81]"},
                                               {"code": "WINDOW_REPLAYED", "path": "observations[82]"}], verdict)

    def test_unsealed_foreign_run_row_holds(self):
        # A record of another run names no window of the carrier, sealed or not. All 81 genuine records
        # present, one unsealed copy under another run's binding: the join holds and credits readback only.
        genuine = list(self.evidence["observations"])
        copy = self.receipt_copy("ext.rea.record", "carrier.tool")
        carrier, discovery = self.document["runs"]
        bound = ("tree", "run_id", "command_sha256", "report_sha256")
        self.assertEqual(copy, {**{name: carrier[name] for name in bound}, "window": copy["window"]})
        for name, value in (("tree", FOREIGN_TREE), *((field, discovery[field]) for field in bound[1:])):
            with self.subTest(field=name):
                self.assertNotEqual(value, carrier[name])
                foreign = {**copy, name: value}
                verdict = self.assertHeld("WINDOW_FOREIGN", observations=[*genuine, foreign],
                                          contracts=(READBACK,))
                self.assertEqual(verdict["reasons"], ["WINDOW_FOREIGN"], verdict)
                self.assertEqual(verdict["findings"],
                                 [{"code": "WINDOW_FOREIGN", "path": f"observations[{len(genuine)}]"}], verdict)
        # The other run of this envelope is foreign as a whole, under the same tree.
        other = self.receipt_copy("ext.rea.record", "carrier.tool", run=1)
        self.assertEqual({name: other[name] for name in bound}, {name: discovery[name] for name in bound})
        verdict = self.assertHeld("WINDOW_FOREIGN", observations=[*genuine, other], contracts=(READBACK,))
        self.assertEqual(verdict["reasons"], ["WINDOW_FOREIGN"], verdict)

    def test_unsealed_receipt_copy_replacing_a_withheld_record_stays_unobserved(self):
        # Only the observer's sealed record satisfies a claim. Its receipt copy supplied in its place
        # leaves the window unobserved, and that is the only finding.
        for route, substitution, _, at in self.claims():
            with self.subTest(route=route, substitution=substitution):
                supplied = deepcopy(self.evidence["observations"])
                index = self.retained_index(route, substitution)
                withheld = supplied[index]
                supplied[index] = self.receipt_copy(route, substitution)
                self.assertEqual(withheld["window"], supplied[index]["window"])
                verdict = self.assertHeld("WINDOW_UNOBSERVED", observations=supplied, contracts=(READBACK,))
                self.assertEqual(verdict["reasons"], ["WINDOW_UNOBSERVED"], verdict)
                self.assertEqual(verdict["findings"], [{"code": "WINDOW_UNOBSERVED", "path": at}], verdict)
                # The genuine record supplied again, before or after the copy: only the copy stands twice.
                for records, replayed in (([*supplied, withheld], f"observations[{index}]"),
                                          ([withheld, *supplied], f"observations[{index + 1}]")):
                    verdict = self.assertHeld("WINDOW_REPLAYED", observations=records, contracts=(READBACK,))
                    self.assertEqual(verdict["reasons"], ["WINDOW_REPLAYED"], verdict)
                    self.assertEqual(verdict["findings"], [{"code": "WINDOW_REPLAYED", "path": replayed}], verdict)
                # A second copy repeats the first; the window stays unobserved.
                copy = supplied[index]
                verdict = self.verify(observations=[*supplied, dict(copy)])
                self.assertEqual((verdict["status"], verdict["contracts"]), ("HOLD", [READBACK]), verdict)
                self.assertEqual(sorted(verdict["reasons"]), ["WINDOW_REPLAYED", "WINDOW_UNOBSERVED"], verdict)
                self.assertIn({"code": "WINDOW_UNOBSERVED", "path": at}, verdict["findings"])
                # The sealed record in place of the copy restores both contracts.
                restored = self.verify(observations=[*supplied[:index], withheld, *supplied[index + 1:]])
                self.assertEqual((restored["status"], restored["contracts"]), ("OK", [EXACT, READBACK]))

    def test_unsealed_rows_naming_no_claimed_window_hold(self):
        # An unsealed record is checked like any supplied record: its run, its window and the window it names.
        genuine = list(self.evidence["observations"])
        copy = self.receipt_copy("ext.rea.record", "carrier.tool")
        at = f"observations[{len(genuine)}]"
        for name, value in (("route", "ext.rea.export"), ("substitution", "unrelated-label")):
            with self.subTest(field=name):
                foreign = {**copy, "window": dict(copy["window"], **{name: value})}
                verdict = self.assertHeld("WINDOW_FOREIGN", observations=[*genuine, foreign],
                                          contracts=(READBACK,))
                self.assertEqual(verdict["reasons"], ["WINDOW_FOREIGN"], verdict)
                self.assertEqual(verdict["findings"], [{"code": "WINDOW_FOREIGN", "path": f"{at}.window"}], verdict)
        for name, value in (("carrier", "other carrier"), ("adverse", {"argv": [""]}),
                            ("events", ["os.exec"]), ("effect_dispatches", 1)):
            with self.subTest(field=name):
                altered = {**copy, "window": dict(copy["window"], **{name: value})}
                verdict = self.assertHeld("WINDOW_BINDING", observations=[*genuine, altered],
                                          contracts=(READBACK,))
                self.assertEqual(verdict["reasons"], ["WINDOW_BINDING"], verdict)
                self.assertEqual(verdict["findings"], [{"code": "WINDOW_BINDING", "path": f"{at}.window"}], verdict)
        for name in ("tree", "run_id", "command_sha256", "report_sha256", "window"):
            with self.subTest(missing=name):
                incomplete = dict(copy)
                del incomplete[name]
                verdict = self.assertHeld("WINDOW_SHAPE", observations=[*genuine, incomplete],
                                          contracts=(READBACK,))
                self.assertEqual(verdict["reasons"], ["WINDOW_SHAPE"], verdict)
                self.assertEqual(verdict["findings"], [{"code": "WINDOW_SHAPE", "path": at}], verdict)
        incomplete = {**copy, "window": {"route": copy["window"]["route"]}}
        verdict = self.assertHeld("WINDOW_SHAPE", observations=[*genuine, incomplete], contracts=(READBACK,))
        self.assertEqual(verdict["findings"], [{"code": "WINDOW_SHAPE", "path": f"{at}.window"}], verdict)
        # A nonce of its own makes it no observer record: the seal decides.
        forged = {**copy, "nonce": copy["command_sha256"]}
        index = self.retained_index("ext.rea.record", "carrier.tool")
        verdict = self.assertHeld("WINDOW_BINDING", observations=[*genuine[:index], *genuine[index + 1:], forged],
                                  contracts=(READBACK,))
        self.assertEqual(sorted(verdict["reasons"]), ["WINDOW_BINDING", "WINDOW_UNOBSERVED"], verdict)

    def test_unsealed_duplicate_with_a_forged_nonce_is_still_a_replay(self):
        # The seal decides whether a record satisfies a claim, not whether it is counted. With all 81
        # genuine records present, a copy carrying a nonce the observer's seals do not answer refuses
        # under WINDOW_BINDING and stands twice like any copy, before or after the genuine record.
        genuine = list(self.evidence["observations"])
        self.assertEqual(self.verify(observations=genuine)["contracts"], [EXACT, READBACK])
        last = f"observations[{len(genuine)}]"
        for route, substitution, _, _ in self.claims():
            index = self.retained_index(route, substitution)
            copy = self.receipt_copy(route, substitution)
            for nonce, kind in ((copy["command_sha256"], "its own command digest"),
                                (genuine[(index + 1) % len(genuine)]["nonce"], "a neighbour's nonce")):
                forged = {**copy, "nonce": nonce}
                for supplied, at in (([*genuine, forged], last), ([forged, *genuine], "observations[0]")):
                    with self.subTest(route=route, substitution=substitution, nonce=kind, at=at):
                        verdict = self.assertHeld("WINDOW_REPLAYED", observations=supplied,
                                                  contracts=(READBACK,))
                        self.assertEqual(verdict["reasons"], ["WINDOW_BINDING", "WINDOW_REPLAYED"], verdict)
                        self.assertEqual(verdict["findings"], [{"code": "WINDOW_BINDING", "path": at},
                                                               {"code": "WINDOW_REPLAYED", "path": at}], verdict)

    def test_forged_nonce_copies_alone_stand_for_nothing_and_repeat_each_other(self):
        # Counted like a copy, a forged copy behaves like one. Alone in place of the withheld genuine
        # record it repeats nothing and leaves that window unobserved; two repeat each other, whether
        # or not the genuine record is present, and so does a forged copy and a nonce-free one.
        genuine = list(self.evidence["observations"])
        for route, substitution, _, at in self.claims():
            with self.subTest(route=route, substitution=substitution):
                index = self.retained_index(route, substitution)
                forged = {**self.receipt_copy(route, substitution), "nonce": "f" * 64}
                verdict = self.assertHeld("WINDOW_BINDING",
                                          observations=[*genuine[:index], forged, *genuine[index + 1:]],
                                          contracts=(READBACK,))
                self.assertEqual(verdict["reasons"], ["WINDOW_BINDING", "WINDOW_UNOBSERVED"], verdict)
                self.assertEqual(verdict["findings"], [{"code": "WINDOW_BINDING", "path": f"observations[{index}]"},
                                                       {"code": "WINDOW_UNOBSERVED", "path": at}], verdict)
        route, substitution = "ext.rea.record", "carrier.tool"
        at = next(claim[3] for claim in self.claims() if claim[:2] == (route, substitution))
        index = self.retained_index(route, substitution)
        withheld = genuine[:index] + genuine[index + 1:]
        self.assertEqual(len(withheld), 80)
        copy = self.receipt_copy(route, substitution)
        forged = {**copy, "nonce": copy["command_sha256"]}
        for case, supplied, expected in (
                # Two forged copies beside every genuine record: each of them stands twice.
                ("two copies, genuine records present", [*genuine, forged, dict(forged)],
                 [("WINDOW_BINDING", "observations[81]"), ("WINDOW_BINDING", "observations[82]"),
                  ("WINDOW_REPLAYED", "observations[81]"), ("WINDOW_REPLAYED", "observations[82]")]),
                # The genuine record withheld: they repeat each other and the window is left unobserved.
                ("two copies, genuine record withheld", [*withheld, forged, dict(forged)],
                 [("WINDOW_BINDING", "observations[80]"), ("WINDOW_BINDING", "observations[81]"),
                  ("WINDOW_REPLAYED", "observations[81]"), ("WINDOW_UNOBSERVED", at)]),
                # A forged copy and a nonce-free copy of one window: the later one stands twice, whichever it is.
                ("forged copy, then nonce-free copy", [*withheld, forged, copy],
                 [("WINDOW_BINDING", "observations[80]"), ("WINDOW_REPLAYED", "observations[81]"),
                  ("WINDOW_UNOBSERVED", at)]),
                ("nonce-free copy, then forged copy", [*withheld, copy, forged],
                 [("WINDOW_BINDING", "observations[81]"), ("WINDOW_REPLAYED", "observations[81]"),
                  ("WINDOW_UNOBSERVED", at)])):
            with self.subTest(case=case):
                verdict = self.assertHeld("WINDOW_REPLAYED", observations=supplied, contracts=(READBACK,))
                self.assertEqual([(item["code"], item["path"]) for item in verdict["findings"]], expected, verdict)

    def test_restoring_identity_inputs_removes_the_refusal_even_under_the_same_label(self):
        effects = FakeEffects()
        slots = FakeSlots(effects, FakeObserver(effects))
        operation = self.document["runs"][0]["contracts"][EXACT]["slots"]["rea"]["operations"]["record"]
        refusals = {refusal["substitution"]: refusal for refusal in operation["refusals"]}
        labels = ("owner_binding", "receipt", "inspector", "receipt_expiry", "retained_readback")
        for label in labels:
            with self.subTest(substitution=label):
                refusal = refusals[label]
                offered = {key: value for key, value in refusal["window"].items()
                           if key not in ("events", "effect_dispatches")}
                adverse, _ = slots.attempt(offered)
                self.assertEqual(adverse["reason"], refusal["reason"])
                relabeled, _ = slots.attempt({**offered, "substitution": "unrelated-label"})
                self.assertEqual(relabeled["reason"], adverse["reason"])
                restored, window = slots.attempt({**offered, "adverse": {}})
                self.assertEqual(window["substitution"], label)
                self.assertEqual(restored["reason"], "production_gates_absent")

    def test_inspecting_the_default_installation_loses_readback_credit(self):
        document = deepcopy(self.document)
        effects = FakeEffects()
        slots = FakeSlots(effects, FakeObserver(effects))
        readback = slots.refusal_readback(inspect_installation="local-1")
        document["runs"][0]["contracts"][READBACK] = readback
        self.assertEqual(readback["target_installation"], "local-2")
        for face, answer in readback["readback"]["faces"].items():
            with self.subTest(face=face):
                reply = answer["reply"]
                self.assertEqual(reply["result"]["payload"]["selected_installation_ref"], "local-1")
                self.assertNotEqual(reply["effective_request_sha256"], accepted.INSPECT_DIGEST)
        verdict = self.assertHeld("TARGET_MISMATCH", document)
        self.assertIn("INSPECT_DIGEST", verdict["reasons"])

    def test_independent_zero_start_is_required_and_live_path_is_parked(self):
        self.assertHeld("START_WITNESS_ABSENT", start_witnesses={CARRIER: self.evidence["start_witnesses"][CARRIER]})
        document = deepcopy(self.document)
        self.assertEqual(document["live"], {"installation_status": "not_installed",
                                           "live_status": "LIVE_EXECUTION_PARKED",
                                           "live_admission_receipt": "AUSENTE", "promotion": False})
        document["live"].update(installation_status="installed", live_status="OK",
                                live_admission_receipt="fixture", promotion=True)
        self.assertHeld("LIVE_PATH_REFUSED", document)

    def test_trace_reconciliation_and_live_refusal_are_public(self):
        for change, reason in (({"scope": "live"}, "LIVE_PATH_REFUSED"),
                               ({"run_id": CARRIER}, "RUNTIME_TRACE_BINDING"),
                               ({"raw_sha256": "0" * 64}, "RUNTIME_TRACE_DIGEST")):
            with self.subTest(change=change):
                witnesses = deepcopy(self.evidence["discovery_witnesses"])
                witnesses[DISCOVERY]["trace"].update(change)
                self.assertHeld(reason, discovery_witnesses=witnesses)
        witnesses = deepcopy(self.evidence["discovery_witnesses"])
        runtime = witnesses[DISCOVERY]
        actual = runtime["dispatches"]
        raw = FakeTracer([actual[0], actual[2], actual[1]]).raw
        runtime["trace"].update(raw=raw, raw_sha256=digest(raw))
        self.assertHeld("RUNTIME_TRACE_DISPATCHES", discovery_witnesses=witnesses)

        pathname, argv = actual[0]
        runtime["dispatches"] = [(pathname, (*argv[:-1], b".")), *actual[1:]]
        raw = FakeTracer(runtime["dispatches"]).raw
        runtime["trace"].update(raw=raw, raw_sha256=digest(raw))
        self.assertHeld("RUNTIME_TRACE_DISPATCHES", discovery_witnesses=witnesses)

    def second_witness(self):
        """The same tree and discovery selection captured again, in memory and under another run ID."""
        _, _, _, trace, _, _ = FakeRunner(self.runner, SECOND).execute(accepted.runner_argv(discover=ROOT))
        return trace

    def test_one_selection_captured_twice_keeps_its_bytes_digest_and_dispatches(self):
        # The runner is held in memory, so the same selection under a distinct run ID frames the same
        # stream. Nothing but the run the capture names tells the two captures apart.
        first = self.evidence["discovery_witnesses"][DISCOVERY]
        second = self.second_witness()
        binding = self.document["runs"][1]
        self.assertEqual((binding["run_id"], first["trace"]["run_id"]), (DISCOVERY, DISCOVERY))
        self.assertNotEqual(second["trace"]["run_id"], first["trace"]["run_id"])
        self.assertEqual(second["trace"]["tree"], TREE)
        self.assertEqual(second["trace"]["raw"], first["trace"]["raw"])
        self.assertEqual(second["trace"]["raw_sha256"], first["trace"]["raw_sha256"])
        self.assertEqual(digest(second["trace"]["raw"]), first["trace"]["raw_sha256"])
        self.assertEqual(second["trace"]["report_sha256"], first["trace"]["report_sha256"])
        self.assertEqual(second["dispatches"], first["dispatches"])
        self.assertEqual(len(second["dispatches"]), 3)
        own = receipts.verify_trace(second["trace"], binding={**binding, "run_id": SECOND},
                                    expected=second["dispatches"])
        self.assertEqual((own["status"], own["reasons"], own["dispatches"]),
                         ("OK", [], second["dispatches"]), own)
        # Under the first run's binding the same bytes are not that run's capture.
        foreign = receipts.verify_trace(second["trace"], binding=binding, expected=first["dispatches"])
        self.assertEqual(foreign["status"], "HOLD", foreign)
        self.assertEqual(foreign["reasons"], ["RUNTIME_TRACE_BINDING"], foreign)
        self.assertEqual(foreign["findings"],
                         [{"code": "RUNTIME_TRACE_BINDING", "path": "run_id", "defect": "RUN_BINDING"}],
                         foreign)
        self.assertIsNone(foreign["dispatches"])

    def test_first_complete_evidence_verifies_both_contracts_and_the_zero_start_witness(self):
        carrier, discovery = self.document["runs"]
        self.assertEqual((list(carrier["contracts"]), discovery["contracts"]), ([EXACT, READBACK], {}))
        self.assertEqual([capture["run_id"] for capture in self.evidence["runner_captures"]],
                         [carrier["run_id"], discovery["run_id"]])
        traced = ("run_id", "tree", "command_sha256", "report_sha256")
        for run in (carrier, discovery):
            start = self.evidence["start_witnesses"][run["run_id"]]
            self.assertIsNot(start, run["zero_start"])
            self.assertEqual(start, run["zero_start"])
            self.assertEqual([start[name] for name in traced], [run[name] for name in traced])
            self.assertEqual((start["process_starts"], start["effect_dispatches"], start["events"],
                              start["control"]), (0, 0, [], ["os.exec"]))
        self.assertEqual(list(self.evidence["discovery_witnesses"]), [DISCOVERY])
        witness = self.evidence["discovery_witnesses"][DISCOVERY]
        self.assertEqual(witness["trace"]["run_id"], discovery["run_id"])
        self.assertEqual(witness["trace"]["report_sha256"], discovery["report_sha256"])
        self.assertEqual(self.verify(), {"status": "OK", "tree": TREE, "contracts": [EXACT, READBACK],
                                         "reasons": [], "findings": []})

    def test_intact_foreign_capture_holds_at_its_binding_and_credits_nothing(self):
        # Equal bytes under another run's binding: the witness is not that run's trace, whatever its
        # content. Only the trace is replaced; the map key and the dispatch list stay the first run's.
        first = self.evidence["discovery_witnesses"][DISCOVERY]
        second = self.second_witness()
        self.assertEqual(second["trace"]["raw"], first["trace"]["raw"])
        witnesses = {DISCOVERY: {**first, "trace": second["trace"]}}
        self.assertEqual(list(witnesses), [DISCOVERY])
        self.assertEqual(witnesses[DISCOVERY]["dispatches"], first["dispatches"])
        verdict = self.assertHeld("RUNTIME_TRACE_BINDING", discovery_witnesses=witnesses, contracts=())
        self.assertEqual(verdict["reasons"], ["RUNTIME_TRACE_BINDING"], verdict)
        self.assertEqual(verdict["findings"],
                         [{"code": "RUNTIME_TRACE_BINDING", "path": "runs[1].runtime_trace.run_id"}], verdict)
        self.assertEqual(verdict["contracts"], [], verdict)
        # The first intact trace again restores the original verdict and both credits.
        restored = self.verify(discovery_witnesses={DISCOVERY: first})
        self.assertEqual(restored, {"status": "OK", "tree": TREE, "contracts": [EXACT, READBACK],
                                    "reasons": [], "findings": []}, restored)
        # Keyed by the foreign run the map names no witness of this join, and credits nothing.
        keyed = self.assertHeld("DISCOVERY_WITNESS_FOREIGN",
                                discovery_witnesses={SECOND: dict(witnesses[DISCOVERY])}, contracts=())
        self.assertEqual(keyed["reasons"], ["DISCOVERY_WITNESS_FOREIGN", "DISCOVERY_WITNESS_ABSENT"], keyed)


if __name__ == "__main__":
    unittest.main()
