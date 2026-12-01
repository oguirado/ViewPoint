# SPDX-License-Identifier: AGPL-3.0-only
"""Fixture-only checks for the SDK primary outcome table and the reply envelope.

Every stimulus comes from ``fixtures/primary_outcomes.json`` and every expected
row is labelled there, independently of the module under test.
"""

import importlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
from copy import deepcopy
from dataclasses import replace

from viewpoint_vision.wire import outcomes as wire

CHECKOUT = Path(os.environ["U01_CHECKOUT"]).resolve()
SDK_ROOT = CHECKOUT / "components" / "vision-sdk"
TEST_DIR = Path(__file__).resolve().parent
FIXTURE_PATH = TEST_DIR.parent / "fixtures" / "primary_outcomes.json"
RUNNER = TEST_DIR / "run_scoped.sh"
DEPENDENCY_PROBE = "U01_OUTCOMES_DEPENDENCY_PROBE"


def load_fixture():
    return json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))


def is_namespace_package(module):
    """A PEP 420 namespace package has no origin file but does have a search path."""
    spec = getattr(module, "__spec__", None)
    return (
        spec is not None
        and spec.origin is None
        and getattr(module, "__file__", None) is None
        and bool(list(spec.submodule_search_locations or ()))
    )



def require_scope(value):
    """The negotiated validator for the one extension this fixture negotiates."""
    return isinstance(value, dict) and isinstance(value.get("scope"), str)


NEGOTIATED = {"vp.vision.ext/v1": require_scope}


def retained_store(fixture):
    return fixture["retained_jobs"]["store"]


def accept_body(body):
    return isinstance(body, dict)


def require_binding(body):
    return isinstance(body, dict) and isinstance(body.get("binding"), dict)


def require_questions(body):
    return (
        isinstance(body, dict)
        and isinstance(body.get("observation_ids"), list)
        and bool(body["observation_ids"])
        and isinstance(body.get("questions"), list)
        and bool(body["questions"])
    )


VALIDATORS = {
    "accept": accept_body,
    "require_binding": require_binding,
    "require_questions": require_questions,
}


def verb_map(fixture, validators=None):
    table = VALIDATORS if validators is None else validators
    return {op: table[name] for op, name in fixture["verbs"].items()}


def select(fixture, stimulus, **kwargs):
    call = {
        "verbs": verb_map(fixture),
        "observed": stimulus.get("observed", {}),
        "origin": stimulus.get("origin", "fixture"),
        "retained": retained_store(fixture),
        "negotiated": NEGOTIATED,
    }
    call.update(kwargs)
    return wire.select(stimulus["envelope"], **call)


def vector(fixture, identifier):
    for item in fixture["vectors"]:
        if item["id"] == identifier:
            return item
    raise AssertionError(f"unknown vector {identifier}")


def oracle(fixture, identifier):
    for item in fixture["oracles"]:
        if item["id"] == identifier:
            return item
    raise AssertionError(f"unknown oracle {identifier}")


def fixture_reply(fixture, item):
    stimulus = deepcopy(item["stimulus"])
    envelope = stimulus["envelope"]
    reply = wire.reply_for(
        select(fixture, stimulus),
        request_id=envelope["request_id"],
        op=envelope["op"],
        envelope=envelope,
        out_root_id=stimulus.get("observed", {}).get("out_root_id"),
        retained=retained_store(fixture),
    )
    return json.loads(json.dumps(reply, allow_nan=False))


def assert_fixture_reply_data(test, fixture, item, reply):
    envelope = item["stimulus"]["envelope"]
    op = envelope["op"]
    test.assertEqual(reply["request_id"], envelope["request_id"])
    test.assertEqual(reply["op"], op if op in fixture["verbs"] else None)
    status = item["expected"]["status"]
    if status in ("ok", "fail"):
        expected = item["stimulus"]["observed"]["result"]
        data = reply["data"]
        test.assertIsInstance(data, dict)
        test.assertEqual(data["schema"], "vp.vision.result/v1")
        test.assertEqual(dict(data, refusals=[]), expected)
        test.assertEqual([r["code"] for r in data["refusals"]], item.get("leg_codes", []))
        if "expected_leg_refusals" in item:
            test.assertEqual(data["refusals"], item["expected_leg_refusals"])
    elif status == "pending":
        test.assertEqual(reply["data"], fixture["negatives"]["pending_retention"]["reported_record"])
        test.assertEqual(reply["data"]["schema"], "vp.vision.queued/v1")
    else:
        test.assertIsNone(reply["data"])


class ScopeTests(unittest.TestCase):
    """The declared memory limits are enforced, not merely recorded."""

    def test_cgroup_scope_and_limits(self):
        hierarchy, controllers, scope = Path("/proc/self/cgroup").read_text(
            encoding="utf-8"
        ).strip().splitlines()[0].split(":", 2)
        self.assertEqual(hierarchy, "0")
        self.assertEqual(controllers, "")
        self.assertTrue(scope.endswith(".scope"), scope)
        root = Path("/sys/fs/cgroup" + scope)
        self.assertEqual((root / "memory.high").read_text().strip(), "6442450944")
        self.assertEqual((root / "memory.max").read_text().strip(), "8589934592")
        self.assertEqual((root / "memory.swap.max").read_text().strip(), "0")

    def test_wrapper_refuses_arguments_after_the_scope_gate(self):
        completed = subprocess.run(
            ["bash", str(RUNNER), "--live"],
            cwd=str(CHECKOUT),
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(completed.returncode, 2)
        self.assertEqual(
            completed.stderr.strip(),
            "U01 outcomes are fixture-only. Live execution is AUSENTE.",
        )
        self.assertIn("U01 cgroup memory limits in bytes", completed.stdout)


class TableTests(unittest.TestCase):
    def setUp(self):
        self.fixture = load_fixture()
        self.rows = wire.validate_table()

    def test_table_is_the_closed_contract_set(self):
        self.assertEqual(len(self.rows), 13)
        self.assertEqual([row.contract_line for row in self.rows], list(range(139, 152)))
        self.assertEqual(
            [row.code for row in self.rows],
            [
                "REQUEST_INVALID",
                "INPUT_INVALID",
                "PIN_MISMATCH",
                "UNSUPPORTED_CAPABILITY",
                "POLICY_DENIED",
                "STALE_OBSERVATION",
                "POOL_TIMEOUT",
                "EVIDENCE_MISSING",
                "UNCERTAIN_OUTCOME",
                "INTERNAL_ERROR",
                None,
                None,
                None,
            ],
        )
        self.assertEqual(
            [row.status for row in self.rows],
            [
                "usage",
                "invalid",
                "invalid",
                "refused",
                "refused",
                "refused",
                "incomplete",
                "incomplete",
                "refused",
                "error",
                "ok",
                "fail",
                "pending",
            ],
        )
        self.assertEqual([row.rc for row in self.rows], [2, 3, 3, 5, 5, 5, 3, 3, 5, 3, 0, 1, 75])

    def test_fixture_labels_agree_with_every_row(self):
        by_row = {item["contract_row"]: item for item in self.fixture["vectors"]}
        self.assertEqual(sorted(by_row), [row.contract_line for row in self.rows])
        for row in self.rows:
            expected = by_row[row.contract_line]["expected"]
            self.assertEqual(expected["code"], row.code, row.contract_line)
            self.assertEqual(expected["status"], row.status, row.contract_line)
            self.assertEqual(expected["rc"], row.rc, row.contract_line)

    def test_every_label_carries_all_five_fields_explicitly(self):
        required = self.fixture["negatives"]["five_field_labels"]["required"]
        self.assertEqual(tuple(required), wire.FIELDS)
        labelled = (
            self.fixture["vectors"]
            + self.fixture["oracles"]
            + self.fixture["incomplete_rows"]["rows"]
        )
        for item in labelled:
            with self.subTest(label=item["id"]):
                self.assertEqual(sorted(item["expected"]), sorted(required))

    def test_retry_distribution_is_closed(self):
        for row in self.rows:
            if row.code is None:
                continue
            self.assertIn(wire.RETRY_BY_CODE[row.code], wire.RETRY_VALUES)
        self.assertEqual(set(wire.RETRY_BY_CODE), {row.code for row in self.rows if row.code})

    def test_every_labelled_literal_declares_its_origin(self):
        cited = {wire.WITHHELD_LITERAL, wire.ACTUATOR_REASON}
        origins = set()
        for item in self.fixture["vectors"] + self.fixture["oracles"]:
            with self.subTest(item=item["id"]):
                origin = item["literal_origin"]
                origins.add(origin)
                if item["expected"]["code"] is None:
                    self.assertIsNone(origin)
                    continue
                self.assertIn(origin, ("contract", "fixture", "u01-diagnostic"))
                self.assertTrue(item["expected"]["literal"])
                if origin == "contract":
                    self.assertIn(item["expected"]["literal"], cited)
                if origin == "u01-diagnostic":
                    self.assertNotIn("literal", item["stimulus"]["observed"])
        self.assertEqual(
            origins, {None, "contract", "fixture", "u01-diagnostic"}
        )

    def test_injected_verb_set_is_the_contract_set(self):
        self.assertEqual(tuple(self.fixture["verbs"]), wire.CONTRACT_VERBS)

    def test_table_digest_is_stable_and_detects_a_corrupted_row(self):
        digest = wire.table_digest()
        self.assertRegex(digest, r"^[0-9a-f]{64}$")
        self.assertEqual(digest, wire.table_digest())
        corruptions = {
            "status-change": wire.Outcome("POOL_TIMEOUT", "refused", 5, 145),
            "boolean-rc": wire.Outcome("EVIDENCE_MISSING", "incomplete", True, 146),
            "float-rc": wire.Outcome("EVIDENCE_MISSING", "incomplete", 3.0, 146),
            "null-code-with-refusal-status": wire.Outcome(None, "refused", 5, 149),
        }
        for name, replacement in corruptions.items():
            with self.subTest(corruption=name):
                corrupted = list(self.rows)
                corrupted[6] = replacement
                with self.assertRaises(wire.OutcomeError) as raised:
                    wire.table_digest(tuple(corrupted))
                self.assertEqual(raised.exception.code, "illegal_pairing")
        short = list(self.rows)[:-1]
        with self.assertRaises(wire.OutcomeError):
            wire.table_digest(tuple(short))
        duplicated = list(self.rows)
        duplicated[7] = duplicated[6]
        with self.assertRaises(wire.OutcomeError) as raised:
            wire.table_digest(tuple(duplicated))
        self.assertEqual(raised.exception.code, "illegal_pairing")
        stranger = list(self.rows)
        stranger[0] = wire.Outcome("BOGUS_CODE", "usage", 2, 139)
        with self.assertRaises(wire.OutcomeError) as raised:
            wire.table_digest(tuple(stranger))
        self.assertEqual(raised.exception.code, "unknown_code")


class PrimaryVectorTests(unittest.TestCase):
    """One independently labelled stimulus for each of the 13 primary outcomes."""

    @classmethod
    def setUpClass(cls):
        cls.fixture = load_fixture()

    def test_every_vector_matches_on_all_five_fields(self):
        for item in self.fixture["vectors"]:
            with self.subTest(vector=item["id"], label=item["label"]):
                decision = select(self.fixture, item["stimulus"])
                self.assertEqual(wire.field_mismatches(decision, item["expected"]), {})

    def test_a_label_that_omits_a_field_is_not_read_as_null(self):
        item = vector(self.fixture, "V11")
        decision = select(self.fixture, item["stimulus"])
        self.assertEqual(wire.field_mismatches(decision, item["expected"]), {})
        for omitted in self.fixture["negatives"]["five_field_labels"]["omitted"]:
            with self.subTest(omitted=omitted):
                label = {k: v for k, v in item["expected"].items() if k not in omitted}
                with self.assertRaises(wire.OutcomeError) as raised:
                    wire.field_mismatches(decision, label)
                self.assertEqual(raised.exception.code, "missing_label")

    def test_every_vector_reports_the_labelled_stage_and_retry(self):
        for item in self.fixture["vectors"]:
            with self.subTest(vector=item["id"]):
                decision = select(self.fixture, item["stimulus"])
                self.assertEqual(decision.stage, item["stage"])
                self.assertEqual(decision.retry, item["retry"])

    def test_every_vector_round_trips_through_the_reply_envelope(self):
        for item in self.fixture["vectors"]:
            with self.subTest(vector=item["id"]):
                reply = fixture_reply(self.fixture, item)
                assert_fixture_reply_data(self, self.fixture, item, reply)
                wire.validate_reply(reply)
                self.assertEqual(
                    wire.outcome_of_reply(reply).contract_line, item["contract_row"]
                )
                self.assertEqual(reply["rc"], item["expected"]["rc"])
                if item["expected"]["code"] is None:
                    self.assertIsNone(reply["refusal"])
                    self.assertEqual(reply["status"], item["expected"]["status"])
                else:
                    self.assertEqual(reply["refusal"]["literal"], item["expected"]["literal"])
                    self.assertEqual(
                        reply["refusal"]["upstream_rc"], item["expected"]["upstream_rc"]
                    )

    def test_null_code_rows_preserve_their_status_and_rc(self):
        decisions = {
            item["expected"]["status"]: select(self.fixture, item["stimulus"])
            for item in self.fixture["vectors"]
            if item["expected"]["code"] is None
        }
        self.assertEqual(sorted(decisions), ["fail", "ok", "pending"])
        for status, decision in decisions.items():
            self.assertIsNone(decision.code)
            self.assertEqual(decision.status, status)
            self.assertEqual(decision.rc, wire.STATUS_RC[status])
            self.assertIsNone(decision.refusal)
        self.assertEqual(decisions["ok"].rc, 0)
        self.assertEqual(decisions["fail"].rc, 1)
        self.assertEqual(decisions["pending"].rc, 75)


class OracleTests(unittest.TestCase):
    """Every delivered oracle is selected here, including O02 and O05."""

    @classmethod
    def setUpClass(cls):
        cls.fixture = load_fixture()

    def test_every_oracle_matches_on_all_five_fields(self):
        self.assertEqual([item["id"] for item in self.fixture["oracles"]],
                         ["O01", "O02", "O03", "O04", "O05"])
        for item in self.fixture["oracles"]:
            with self.subTest(oracle=item["id"], label=item["label"]):
                decision = select(self.fixture, item["stimulus"])
                self.assertEqual(wire.field_mismatches(decision, item["expected"]), {})

    def test_every_oracle_round_trips_through_the_reply_envelope(self):
        for item in self.fixture["oracles"]:
            with self.subTest(oracle=item["id"]):
                reply = fixture_reply(self.fixture, item)
                assert_fixture_reply_data(self, self.fixture, item, reply)
                wire.validate_reply(reply)
                self.assertEqual(
                    (reply["status"], reply["rc"]),
                    (item["expected"]["status"], item["expected"]["rc"]),
                )
                if item["expected"]["code"] is None:
                    self.assertIsNone(reply["refusal"])
                else:
                    self.assertEqual(reply["refusal"]["code"], item["expected"]["code"])
                    self.assertEqual(reply["refusal"]["literal"], item["expected"]["literal"])
                    self.assertEqual(
                        reply["refusal"]["upstream_rc"], item["expected"]["upstream_rc"]
                    )

    def test_the_oracles_reach_distinct_codes(self):
        codes = {
            item["id"]: select(self.fixture, item["stimulus"]).code
            for item in self.fixture["oracles"]
        }
        self.assertEqual(codes["O02"], "POLICY_DENIED")
        self.assertEqual(codes["O05"], "REQUEST_INVALID")
        self.assertNotEqual(codes["O01"], codes["O02"])
        self.assertNotEqual(codes["O02"], codes["O05"])


class VerbBodyTests(unittest.TestCase):
    """The injected verb set and body validator separate the two usage codes."""

    @classmethod
    def setUpClass(cls):
        cls.fixture = load_fixture()

    def test_unknown_verb_is_a_request_error(self):
        decision = select(self.fixture, vector(self.fixture, "V01")["stimulus"])
        self.assertEqual(decision.code, "REQUEST_INVALID")
        self.assertEqual(decision.status, "usage")

    def test_recognised_verb_with_bad_body_is_an_input_error(self):
        decision = select(self.fixture, vector(self.fixture, "V02")["stimulus"])
        self.assertEqual(decision.code, "INPUT_INVALID")
        self.assertEqual(decision.status, "invalid")

    def test_same_verb_accepts_a_valid_body(self):
        stimulus = json.loads(json.dumps(vector(self.fixture, "V02")["stimulus"]))
        stimulus["envelope"]["body"] = {
            "observation_ids": ["obs-u01"],
            "questions": [{"id": "q1", "kind": "ve.diff"}],
        }
        stimulus["observed"] = {"folded": {"verdict": "pass"}}
        decision = select(self.fixture, stimulus)
        self.assertEqual((decision.code, decision.status, decision.rc), (None, "ok", 0))

    def test_envelope_malformations_are_request_errors(self):
        base = vector(self.fixture, "V01")["stimulus"]
        cases = {
            "not-an-object": ["vp.vision.request/v1"],
            "missing-schema": {"request_id": "req-1", "op": "capabilities", "body": {}},
            "wrong-schema": {
                "schema": "vp.vision.request/v2",
                "request_id": "req-1",
                "op": "capabilities",
                "body": {},
            },
            "empty-request-id": {
                "schema": "vp.vision.request/v1",
                "request_id": "",
                "op": "capabilities",
                "body": {},
            },
            "op-not-a-string": {
                "schema": "vp.vision.request/v1",
                "request_id": "req-1",
                "op": 7,
                "body": {},
            },
            "missing-body": {
                "schema": "vp.vision.request/v1",
                "request_id": "req-1",
                "op": "capabilities",
            },
            "unsupported-flag": {
                "schema": "vp.vision.request/v1",
                "request_id": "req-1",
                "op": "capabilities",
                "body": {},
                "dry_run": True,
            },
            "malformed-extensions": {
                "schema": "vp.vision.request/v1",
                "request_id": "req-1",
                "op": "capabilities",
                "body": {},
                "extensions": [],
            },
        }
        for name, envelope in cases.items():
            with self.subTest(case=name):
                stimulus = dict(base, envelope=envelope)
                decision = select(self.fixture, stimulus)
                self.assertEqual(
                    (decision.code, decision.status, decision.rc),
                    ("REQUEST_INVALID", "usage", 2),
                )

    def test_malformed_envelope_precedes_an_unreadable_condition(self):
        stimulus = {
            "envelope": {"schema": "vp.vision.request/v1", "op": "verify"},
            "observed": {"evidence": "gone"},
        }
        decision = select(self.fixture, stimulus)
        self.assertEqual((decision.code, decision.status, decision.rc), ("REQUEST_INVALID", "usage", 2))

    def test_a_supplied_adapter_exit_code_follows_the_selected_condition(self):
        table = self.fixture["negatives"]["upstream_rc"]
        self.assertEqual(sorted(table["expected_when_supplied"]), sorted(
            item["id"] for item in self.fixture["vectors"]
        ))
        for item in self.fixture["vectors"]:
            with self.subTest(vector=item["id"]):
                stimulus = json.loads(json.dumps(item["stimulus"]))
                stimulus["observed"]["upstream_rc"] = table["supplied"]
                self.assertEqual(
                    select(self.fixture, stimulus).upstream_rc,
                    table["expected_when_supplied"][item["id"]],
                )

    def test_an_absent_adapter_exit_code_stays_null(self):
        table = self.fixture["negatives"]["upstream_rc"]
        for item in self.fixture["vectors"]:
            with self.subTest(vector=item["id"]):
                stimulus = json.loads(json.dumps(item["stimulus"]))
                stimulus["observed"].pop("upstream_rc", None)
                self.assertEqual(
                    select(self.fixture, stimulus).upstream_rc,
                    table["expected_when_absent"][item["id"]],
                )

    def test_an_unmapped_provider_failure_keeps_the_top_level_code(self):
        table = self.fixture["negatives"]["upstream_rc"]
        fallback = table["provider_fallback"]
        stimulus = json.loads(json.dumps(vector(self.fixture, fallback["vector"])["stimulus"]))
        stimulus["observed"]["upstream_rc"] = table["supplied"]
        if fallback["drop_nested_rc"]:
            stimulus["observed"]["provider"].pop("upstream_rc")
        decision = select(self.fixture, stimulus)
        self.assertEqual((decision.code, decision.status, decision.rc), ("INTERNAL_ERROR", "error", 3))
        self.assertEqual(decision.upstream_rc, fallback["expected"])
        reply = wire.reply_for(decision, request_id="req-u01-v10", op="observe")
        self.assertEqual(reply["refusal"]["upstream_rc"], fallback["expected"])

    def test_a_lost_delivery_has_no_provider_or_pool_exit_code(self):
        stimulus = json.loads(json.dumps(vector(self.fixture, "V09")["stimulus"]))
        stimulus["observed"]["upstream_rc"] = 9
        decision = select(self.fixture, stimulus)
        self.assertEqual((decision.code, decision.status, decision.rc), ("UNCERTAIN_OUTCOME", "refused", 5))
        self.assertIsNone(decision.upstream_rc)
        self.assertIsNone(decision.refusal["upstream_rc"])

    def test_a_refusal_carries_the_decision_origin(self):
        decision = select(self.fixture, vector(self.fixture, "V03")["stimulus"])
        self.assertEqual(decision.refusal["origin"], "fixture")
        self.assertEqual(decision.origin, "fixture")

    def test_body_never_reaches_the_ladder_when_the_envelope_is_broken(self):
        broken = {
            "schema": "vp.vision.request/v1",
            "request_id": "req-u01",
            "op": "verify",
        }
        decisions = {
            "broken-envelope": select(self.fixture, {"envelope": broken, "observed": {}}),
            "valid-envelope": select(
                self.fixture,
                dict(vector(self.fixture, "V02")["stimulus"]),
            ),
        }
        self.assertEqual(decisions["broken-envelope"].code, "REQUEST_INVALID")
        self.assertEqual(decisions["valid-envelope"].code, "INPUT_INVALID")

    def test_validator_exception_classes_split_rejection_from_error(self):
        envelope = vector(self.fixture, "V02")["stimulus"]["envelope"]

        def rejects(body):
            raise ValueError("questions must be non-empty")

        def breaks(body):
            raise AttributeError("registry entry missing")

        rejected = wire.select(envelope, verbs={"verify": rejects}, observed={})
        case = self.fixture["negatives"]["upstream_rc"]["body_exception"]
        broken = wire.select(envelope, verbs={"verify": breaks}, observed=case["observed"])
        self.assertEqual((rejected.code, rejected.status, rejected.rc), ("INPUT_INVALID", "invalid", 3))
        self.assertEqual((broken.code, broken.status, broken.rc), ("INTERNAL_ERROR", "error", 3))
        self.assertEqual(broken.literal, "AttributeError in the body validator")
        self.assertEqual(broken.stage, "body")
        self.assertEqual(broken.upstream_rc, case["upstream_rc"])
        reply = wire.reply_for(broken, request_id=envelope["request_id"], op="verify")
        self.assertEqual(reply["refusal"]["upstream_rc"], case["upstream_rc"])

    def test_discrimination_depends_on_the_injected_validator(self):
        permissive = {op: accept_body for op in self.fixture["verbs"]}
        item = vector(self.fixture, "V02")
        decision = wire.select(
            item["stimulus"]["envelope"],
            verbs=permissive,
            observed={"folded": {"verdict": "pass"}},
        )
        self.assertNotEqual(decision.code, "INPUT_INVALID")
        self.assertNotEqual(wire.field_mismatches(decision, item["expected"]), {})

    def test_request_extensions_use_the_injected_negotiator(self):
        cases = self.fixture["negatives"]["extension_cases"]["request"]
        passed = {"folded": {"verdict": "pass"}}
        allowed = wire.select(
            cases["valid"],
            verbs=verb_map(self.fixture),
            observed=passed,
            negotiated=NEGOTIATED,
        )
        self.assertEqual((allowed.code, allowed.status, allowed.rc), (None, "ok", 0))
        unknown = wire.select(
            cases["unknown_key"], verbs=verb_map(self.fixture), observed={}, negotiated=NEGOTIATED
        )
        self.assertEqual((unknown.code, unknown.status, unknown.rc), ("REQUEST_INVALID", "usage", 2))
        self.assertIn("unnegotiated extension", unknown.literal)
        malformed = wire.select(
            cases["malformed_value"],
            verbs=verb_map(self.fixture),
            observed={},
            negotiated=NEGOTIATED,
        )
        self.assertEqual(malformed.code, "REQUEST_INVALID")
        self.assertIn("malformed extension payload", malformed.literal)
        unnegotiated = wire.select(
            cases["valid"], verbs=verb_map(self.fixture), observed={}, negotiated={}
        )
        self.assertEqual(unnegotiated.code, "REQUEST_INVALID")
        self.assertIn("unnegotiated extension", unnegotiated.literal)
        with self.assertRaises(wire.OutcomeError) as raised:
            wire.select(
                cases["valid"],
                verbs=verb_map(self.fixture),
                observed={},
                negotiated={"vp.vision.ext/v1": "require_scope"},
            )
        self.assertEqual(raised.exception.code, "invalid_negotiator")

    def test_invalid_request_extension_key_is_refused_even_when_negotiated(self):
        cases = self.fixture["negatives"]["extension_cases"]
        envelope = dict(cases["request"]["valid"], extensions=cases["reply"]["unnamespaced_key"])
        validators = {key: require_scope for key in envelope["extensions"]}
        with self.assertRaises(wire.OutcomeError) as raised:
            wire.select(
                envelope,
                verbs=verb_map(self.fixture),
                observed={"folded": {"verdict": "pass"}},
                negotiated=validators,
            )
        self.assertEqual(raised.exception.code, "invalid_negotiator")


class PendingTests(unittest.TestCase):
    """75 needs work this receiver retained and this call can resume (:151,155)."""

    @classmethod
    def setUpClass(cls):
        cls.fixture = load_fixture()
        cls.cases = cls.fixture["negatives"]["pending_retention"]
        cls.item = vector(cls.fixture, "V13")
        cls.envelope = cls.item["stimulus"]["envelope"]

    def emit(self, decision, **overrides):
        arguments = {
            "request_id": self.envelope["request_id"],
            "op": self.envelope["op"],
            "retained": retained_store(self.fixture),
            "envelope": self.envelope,
            "out_root_id": self.item["stimulus"]["observed"]["out_root_id"],
        }
        return wire.reply_for(decision, **dict(arguments, **overrides))

    def test_pending_needs_a_durable_job_and_resume_binding(self):
        decision = select(self.fixture, self.item["stimulus"])
        self.assertEqual((decision.status, decision.rc), ("pending", 75))
        record = wire.job_record(decision.job)
        self.assertEqual(tuple(wire.QUEUED_MEMBERS), tuple(self.cases["closed_record_members"]))
        self.assertEqual(sorted(record), sorted(self.cases["queued_schema_members"]))
        self.assertEqual(record["schema"], "vp.vision.queued/v1")
        self.assertEqual(record["job_id"], "job-u01-v13")
        self.assertEqual(
            record["request_sha256"], wire.request_digest(self.envelope)
        )

    def test_resume_reads_the_retained_work(self):
        store = retained_store(self.fixture)
        job_id = self.cases["reported_record"]["job_id"]
        self.assertIn(job_id, store)
        work = wire.resume(
            store, job_id, envelope=self.envelope, out_root_id="out-u01"
        )
        self.assertEqual(work, store[job_id])
        self.assertEqual(sorted(work), sorted(self.cases["closed_record_members"]))

    def test_a_record_nobody_retained_is_refused(self):
        case = self.cases["never_retained"]
        self.assertEqual(sorted(case["record"]), sorted(self.cases["closed_record_members"]))
        wire.job_record(case["record"])
        with self.assertRaises(wire.OutcomeError) as raised:
            wire.resume(
                case["store"],
                case["record"]["job_id"],
                envelope=self.envelope,
                out_root_id="out-u01",
            )
        self.assertEqual(raised.exception.code, case["error"])
        stimulus = json.loads(json.dumps(self.item["stimulus"]))
        stimulus["observed"]["job"] = case["record"]
        with self.assertRaises(wire.OutcomeError) as raised:
            select(self.fixture, stimulus, retained=case["store"])
        self.assertEqual(raised.exception.code, case["error"])

    def test_a_receiver_record_that_differs_from_the_reported_one_is_refused(self):
        case = self.cases["reported_but_not_stored"]
        stimulus = json.loads(json.dumps(self.item["stimulus"]))
        stimulus["observed"]["job"] = case["record"]
        with self.assertRaises(wire.OutcomeError) as raised:
            select(self.fixture, stimulus, retained=case["store"])
        self.assertEqual(raised.exception.code, case["error"])

    def test_a_different_output_root_cannot_resume_the_work(self):
        case = self.cases["different_out_root"]
        with self.assertRaises(wire.OutcomeError) as raised:
            wire.resume(
                case["store"],
                case["record"]["job_id"],
                envelope=self.envelope,
                out_root_id=case["out_root_id"],
            )
        self.assertEqual(raised.exception.code, case["error"])
        stimulus = json.loads(json.dumps(self.item["stimulus"]))
        stimulus["observed"]["out_root_id"] = case["out_root_id"]
        with self.assertRaises(wire.OutcomeError) as raised:
            select(self.fixture, stimulus, retained=case["store"])
        self.assertEqual(raised.exception.code, case["error"])

    def test_a_different_request_digest_cannot_resume_the_work(self):
        case = self.cases["different_request"]
        with self.assertRaises(wire.OutcomeError) as raised:
            wire.resume(
                case["store"],
                case["record"]["job_id"],
                envelope=self.envelope,
                out_root_id="out-u01",
            )
        self.assertEqual(raised.exception.code, case["error"])

    def test_the_closed_queued_record_rejects_open_short_and_malformed_records(self):
        for name in (
            "open_member_record",
            "missing_member_record",
            "empty_job_id",
            "malformed_digest",
        ):
            with self.subTest(case=name):
                case = self.cases[name]
                with self.assertRaises(wire.OutcomeError) as raised:
                    wire.job_record(case["record"])
                self.assertEqual(raised.exception.code, case["error"])
        for candidate in (None, {"schema": "vp.vision.status/v1"}):
            with self.assertRaises(wire.OutcomeError):
                wire.job_record(candidate)

    def test_pending_reply_carries_the_retained_job_and_refuses_an_override(self):
        decision = select(self.fixture, self.item["stimulus"])
        reply = self.emit(decision, negotiated=NEGOTIATED)
        self.assertEqual(reply["rc"], 75)
        self.assertEqual(reply["data"], decision.job)
        self.assertEqual(
            self.emit(decision, data=dict(decision.job))["data"],
            decision.job,
        )
        with self.assertRaises(wire.OutcomeError) as raised:
            self.emit(decision, data=self.cases["reply_override"]["data"])
        self.assertEqual(raised.exception.code, self.cases["reply_override"]["error"])
        with self.assertRaises(wire.OutcomeError) as raised:
            wire.validate_reply(dict(reply, data=None))
        self.assertEqual(raised.exception.code, "illegal_pairing")

    def test_status_request_record_is_refused_as_pending_reply_data(self):
        decision = select(self.fixture, self.item["stimulus"])
        reply = self.emit(decision)
        status_data = dict(reply["data"], schema=self.cases["status_request_schema"])
        with self.assertRaises(wire.OutcomeError) as raised:
            wire.validate_reply(dict(reply, data=status_data))
        self.assertEqual(raised.exception.code, "illegal_pairing")

    def test_pending_status_emits_null_data_after_rechecking_the_binding(self):
        decision = select(self.fixture, self.item["stimulus"])
        reply = self.emit(decision, op="status")
        self.assertEqual((reply["op"], reply["status"], reply["rc"]), ("status", "pending", 75))
        self.assertIsNone(reply["data"])
        wire.validate_reply(reply)
        for overrides, code in (
            ({"data": decision.job}, "reply_override"),
            ({"retained": {}}, "job_not_retained"),
            ({"out_root_id": self.cases["different_out_root"]["out_root_id"]}, "resume_conflict"),
            ({"envelope": dict(self.envelope, body={})}, "resume_conflict"),
        ):
            with self.subTest(overrides=overrides):
                with self.assertRaises(wire.OutcomeError) as raised:
                    self.emit(decision, op="status", **overrides)
                self.assertEqual(raised.exception.code, code)

    def test_decode_uses_the_pending_shape_for_the_named_verb(self):
        decision = select(self.fixture, self.item["stimulus"])
        verify = self.emit(decision)
        wire.validate_reply(verify)
        wire.validate_reply(dict(verify, op="status", data=None))
        for changes in ({"op": "status"}, {"op": None}, {"op": "verify", "data": None}):
            with self.subTest(changes=changes):
                with self.assertRaises(wire.OutcomeError) as raised:
                    wire.validate_reply(dict(verify, **changes))
                self.assertEqual(raised.exception.code, "illegal_pairing")

    def test_pending_without_a_verb_is_refused_at_both_boundaries(self):
        decision = select(self.fixture, self.item["stimulus"])
        with self.assertRaises(wire.OutcomeError) as raised:
            self.emit(decision, op=None)
        self.assertEqual(raised.exception.code, "resume_conflict")
        reply = dict(self.emit(decision), op=None)
        with self.assertRaises(wire.OutcomeError) as raised:
            wire.validate_reply(reply)
        self.assertEqual(raised.exception.code, "illegal_pairing")

    def test_a_retained_record_cannot_be_reopened_under_an_alias(self):
        record = self.cases["reported_record"]
        alias = self.cases["aliased_job_id"]
        store = {alias: record}
        with self.assertRaises(wire.OutcomeError) as raised:
            wire.resume(store, alias, envelope=self.envelope, out_root_id=record["out_root_id"])
        self.assertEqual(raised.exception.code, "job_not_retained")

    def test_a_hand_built_pending_decision_cannot_bypass_retention(self):
        decision = wire.Decision(
            None, "pending", 75, None, None, "job", None, "fixture",
            job=self.cases["reported_record"],
        )
        with self.assertRaises(wire.OutcomeError) as raised:
            self.emit(decision, retained={})
        self.assertEqual(raised.exception.code, "job_not_retained")

    def test_pending_emission_checks_every_binding_again(self):
        decision = select(self.fixture, self.item["stimulus"])
        alias_record = dict(decision.job, job_id=self.cases["aliased_job_id"])
        cases = (
            ({"retained": {decision.job["job_id"]: alias_record}}, "job_not_retained"),
            ({"out_root_id": self.cases["different_out_root"]["out_root_id"]}, "resume_conflict"),
            ({"envelope": dict(self.envelope, body={})}, "resume_conflict"),
            ({"op": "observe"}, "resume_conflict"),
        )
        for overrides, code in cases:
            with self.subTest(overrides=overrides):
                with self.assertRaises(wire.OutcomeError) as raised:
                    self.emit(decision, **overrides)
                self.assertEqual(raised.exception.code, code)


class ExpiredWaitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture = load_fixture()

    def test_expired_wait_is_pool_timeout_incomplete_three(self):
        decision = select(self.fixture, vector(self.fixture, "V07")["stimulus"])
        self.assertEqual((decision.code, decision.status, decision.rc), ("POOL_TIMEOUT", "incomplete", 3))
        self.assertEqual(decision.literal, "shared FIFO lease wait expired")
        self.assertEqual(decision.upstream_rc, 3)

    def test_an_expired_lease_beats_the_retained_job(self):
        item = vector(self.fixture, "V13")
        stimulus = deepcopy(item["stimulus"])
        self.assertEqual(wire.field_mismatches(select(self.fixture, stimulus), item["expected"]), {})
        self.assertEqual(fixture_reply(self.fixture, item)["data"], stimulus["observed"]["job"])
        case = self.fixture["negatives"]["pending_retention"]["with_expired_lease"]
        stimulus["observed"].update(case["observation"])
        for lease in (case["observation"]["lease"], "timed_out"):
            with self.subTest(lease=lease):
                stimulus["observed"]["lease"] = lease
                decision = select(self.fixture, stimulus)
                self.assertEqual(wire.field_mismatches(decision, case["expected"]), {})
                self.assertIsNone(decision.job)
                reply = fixture_reply(self.fixture, dict(item, stimulus=stimulus))
                self.assertIsNone(reply["data"])
                self.assertEqual(reply["refusal"]["code"], case["expected"]["code"])

    def test_pool_timeout_and_evidence_missing_share_status_and_rc(self):
        timeout = select(self.fixture, vector(self.fixture, "V07")["stimulus"])
        missing = select(self.fixture, vector(self.fixture, "V08")["stimulus"])
        self.assertNotEqual(timeout.code, missing.code)
        self.assertEqual((timeout.status, timeout.rc), (missing.status, missing.rc))

    def test_unknown_fold_uses_the_enumerated_blocking_leg(self):
        item = oracle(self.fixture, "O04")
        decision = select(self.fixture, item["stimulus"])
        self.assertEqual(wire.field_mismatches(decision, item["expected"]), {})

    def test_competing_blockers_need_u01f_order(self):
        item = oracle(self.fixture, "O04")
        base = item["stimulus"]
        for folded in ({"verdict": "unknown"}, {"verdict": "unknown", "blocking": []}, None):
            with self.subTest(folded=folded):
                stimulus = dict(base, observed=dict(base["observed"], folded=folded))
                with self.assertRaises(wire.OutcomeError) as raised:
                    select(self.fixture, stimulus)
                self.assertEqual(raised.exception.code, "invalid_folded")

    def test_unknown_fold_rejects_a_listed_blocker_that_was_never_observed(self):
        base = oracle(self.fixture, "O04")["stimulus"]
        stimulus = dict(base, observed=dict(base["observed"], lease="held"))
        with self.assertRaises(wire.OutcomeError) as raised:
            select(self.fixture, stimulus)
        self.assertEqual(raised.exception.code, "invalid_folded")

    def test_empty_fold_has_no_outcome(self):
        with self.assertRaises(wire.OutcomeError) as raised:
            select(self.fixture, {"envelope": vector(self.fixture, "V11")["stimulus"]["envelope"], "observed": {}})
        self.assertEqual(raised.exception.code, "no_outcome")

    def test_an_unknown_fold_reports_the_ordered_first_blocking_leg(self):
        rows = {row["id"]: row for row in self.fixture["incomplete_rows"]["rows"]}
        for identifier, code in (("R05", "EVIDENCE_MISSING"), ("R06", "POOL_TIMEOUT")):
            with self.subTest(row=identifier):
                decision = select(self.fixture, rows[identifier]["stimulus"])
                self.assertEqual(decision.code, code)
                self.assertEqual((decision.status, decision.rc), ("incomplete", 3))

    def test_the_two_orders_differ_only_in_the_code(self):
        rows = {row["id"]: row for row in self.fixture["incomplete_rows"]["rows"]}
        first = select(self.fixture, rows["R05"]["stimulus"])
        second = select(self.fixture, rows["R06"]["stimulus"])
        self.assertNotEqual(first.code, second.code)
        self.assertEqual((first.status, first.rc), (second.status, second.rc))
        self.assertEqual((first.literal, second.literal), ("evidence leg", "lease leg"))

    def test_an_unknown_fold_without_a_blocker_reports_the_evidence_leg(self):
        stimulus = json.loads(json.dumps(vector(self.fixture, "V11")["stimulus"]))
        stimulus["observed"] = {"folded": {"verdict": "unknown"}}
        decision = select(self.fixture, stimulus)
        self.assertEqual(
            (decision.code, decision.status, decision.rc), ("EVIDENCE_MISSING", "incomplete", 3)
        )
        self.assertEqual(decision.literal, "evidence leg")

    def test_an_empty_blocking_list_still_reports_the_evidence_leg(self):
        case = self.fixture["negatives"]["blocking_legs"]["unlisted_leg_ignored"]
        stimulus = json.loads(json.dumps(vector(self.fixture, "V11")["stimulus"]))
        stimulus["observed"] = {
            "folded": {"verdict": case["verdict"], "blocking": case["blocking"]}
        }
        decision = select(self.fixture, stimulus)
        self.assertEqual(decision.code, case["code"])
        self.assertEqual(decision.literal, "evidence leg")

    def test_a_fail_keeps_the_ordered_legs(self):
        rows = {row["id"]: row for row in self.fixture["incomplete_rows"]["rows"]}
        decision = select(self.fixture, rows["R07"]["stimulus"])
        self.assertEqual((decision.status, decision.rc), ("fail", 1))
        self.assertEqual([r["code"] for r in decision.leg_refusals], rows["R07"]["leg_codes"])
        self.assertEqual(
            [r["literal"] for r in decision.leg_refusals],
            ["evidence leg timed out", "lease leg timed out"],
        )

    def test_every_fail_leg_carries_the_selected_condition_code(self):
        stimulus = json.loads(json.dumps(vector(self.fixture, "V11")["stimulus"]))
        stimulus["observed"] = {
            "folded": {"verdict": "fail", "blocking": ["evidence", "lease"]},
            "lease": "timed_out",
            "evidence": "expired",
            "upstream_rc": 3,
        }
        decision = select(self.fixture, stimulus)
        self.assertEqual(decision.upstream_rc, None)
        self.assertEqual([record["upstream_rc"] for record in decision.leg_refusals], [None, 3])

    def test_a_malformed_blocking_list_is_invalid(self):
        base = vector(self.fixture, "V11")["stimulus"]
        for name in ("unknown_leg", "repeated_leg", "not_a_list"):
            case = self.fixture["negatives"]["blocking_legs"][name]
            with self.subTest(case=name):
                stimulus = json.loads(json.dumps(base))
                stimulus["observed"] = {
                    "folded": {"verdict": "unknown", "blocking": case["blocking"]}
                }
                with self.assertRaises(wire.OutcomeError) as raised:
                    select(self.fixture, stimulus)
                self.assertEqual(raised.exception.code, case["error"])

    def test_pass_with_a_blocking_leg_is_an_illegal_pairing(self):
        stimulus = json.loads(json.dumps(vector(self.fixture, "V11")["stimulus"]))
        stimulus["observed"]["lease"] = "expired"
        with self.assertRaises(wire.OutcomeError) as raised:
            select(self.fixture, stimulus)
        self.assertEqual(raised.exception.code, "illegal_pairing")


class FailOutranksTimeoutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture = load_fixture()

    def test_valid_fail_is_primary_and_the_leg_diagnostic_is_retained(self):
        item = oracle(self.fixture, "O03")
        decision = select(self.fixture, item["stimulus"])
        self.assertEqual(wire.field_mismatches(decision, item["expected"]), {})
        self.assertEqual(decision.status, "fail")
        self.assertEqual(decision.rc, 1)
        self.assertEqual([record["code"] for record in decision.leg_refusals], item["leg_codes"])
        self.assertIsNone(decision.refusal)
        reply = wire.reply_for(decision, request_id="req-u01-o03", op="verify")
        self.assertIsNone(reply["refusal"])
        self.assertEqual(reply["rc"], 1)
        self.assertEqual(reply["data"]["refusals"], item["expected_leg_refusals"])

    def test_explicit_empty_blocking_order_keeps_fail_diagnostics(self):
        item = oracle(self.fixture, "O03")
        stimulus = item["stimulus"]
        observed = dict(stimulus["observed"], folded={"verdict": "fail", "blocking": []})
        decision = select(self.fixture, dict(stimulus, observed=observed))
        self.assertEqual(wire.field_mismatches(decision, item["expected"]), {})
        reply = wire.reply_for(decision, request_id=stimulus["envelope"]["request_id"], op="verify")
        self.assertEqual(reply["data"]["refusals"], item["expected_leg_refusals"])

    def test_a_fail_cannot_report_an_unwitnessed_lease_timeout(self):
        item = oracle(self.fixture, "O03")
        case = self.fixture["negatives"]["blocking_legs"]["unwitnessed_fail_leg"]
        stimulus = deepcopy(item["stimulus"])
        stimulus["observed"]["folded"] = case["folded"]
        stimulus["observed"]["lease"] = "timed_out"
        decision = select(self.fixture, stimulus)
        self.assertEqual(wire.field_mismatches(decision, item["expected"]), {})
        reply = fixture_reply(self.fixture, dict(item, stimulus=stimulus))
        self.assertEqual(reply["data"]["refusals"], item["expected_leg_refusals"])
        stimulus["observed"]["lease"] = case["lease"]
        with self.assertRaises(wire.OutcomeError) as raised:
            select(self.fixture, stimulus)
        self.assertEqual(raised.exception.code, case["error"])


class WithholdingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture = load_fixture()

    def test_sensitive_diagnostics_are_withheld(self):
        for literal in self.fixture["negatives"]["withholding"]["sensitive"]:
            with self.subTest(literal=literal):
                self.assertEqual(wire.withhold(literal), (wire.WITHHELD_LITERAL, True))

    def test_benign_diagnostics_survive(self):
        for literal in self.fixture["negatives"]["withholding"]["benign"]:
            with self.subTest(literal=literal):
                self.assertEqual(wire.withhold(literal), (literal, False))

    def test_withheld_payload_becomes_a_platform_refusal(self):
        secret = self.fixture["negatives"]["withholding"]["sensitive"][0]
        stimulus = json.loads(json.dumps(vector(self.fixture, "V10")["stimulus"]))
        stimulus["observed"]["provider"]["literal"] = secret
        decision = select(self.fixture, stimulus)
        self.assertEqual(decision.code, "INTERNAL_ERROR")
        self.assertEqual((decision.status, decision.rc), ("error", 3))
        self.assertEqual(decision.literal, wire.WITHHELD_LITERAL)
        self.assertEqual(decision.refusal["origin"], "platform")
        self.assertEqual(decision.refusal["upstream_rc"], 70)
        reply = wire.reply_for(decision, request_id="req-u01-v10", op="observe")
        self.assertNotIn("sk-live", json.dumps(reply))
        with self.assertRaises(wire.OutcomeError):
            wire.validate_refusal(dict(decision.refusal, origin="fixture"))

    def test_a_bare_credential_is_withheld_without_its_label(self):
        bare = "sk-live-9f8e7d6c5b4a"
        self.assertEqual(wire.withhold(bare), (wire.WITHHELD_LITERAL, True))
        stimulus = json.loads(json.dumps(vector(self.fixture, "V10")["stimulus"]))
        stimulus["observed"]["provider"]["literal"] = f"rejected {bare} at the boundary"
        decision = select(self.fixture, stimulus)
        self.assertEqual(decision.literal, wire.WITHHELD_LITERAL)
        self.assertEqual(decision.refusal["origin"], "platform")
        self.assertEqual(decision.upstream_rc, 70)
        reply = wire.reply_for(decision, request_id="req-u01-v10", op="observe")
        serialized = json.dumps(reply)
        self.assertNotIn("sk-live", serialized)
        self.assertNotIn("9f8e7d6c5b4a", serialized)

    def test_the_producer_mark_withholds_a_payload_of_benign_shape(self):
        case = self.fixture["negatives"]["withholding"]["producer_marked"]
        self.assertEqual(wire.withhold(case["literal"]), (case["literal"], False))
        stimulus = json.loads(json.dumps(vector(self.fixture, "V10")["stimulus"]))
        stimulus["observed"]["provider"]["literal"] = case["literal"]
        stimulus["observed"]["sensitive"] = case["mark"]
        decision = select(self.fixture, stimulus)
        self.assertEqual(decision.literal, wire.WITHHELD_LITERAL)
        self.assertEqual(decision.refusal["origin"], "platform")
        self.assertEqual(decision.upstream_rc, 70)
        with self.assertRaises(wire.OutcomeError) as raised:
            wire.withhold(case["literal"], sensitive="yes")
        self.assertEqual(raised.exception.code, "invalid_sensitivity")

    def test_a_serialized_reply_cannot_carry_a_bare_credential(self):
        decision = select(self.fixture, vector(self.fixture, "V03")["stimulus"])
        reply = wire.reply_for(decision, request_id="req-u01-v03", op="observe")
        leaked = dict(decision.refusal, literal="sk-live-9f8e7d6c5b4a")
        wire.validate_refusal(decision.refusal)
        with self.assertRaises(wire.OutcomeError) as raised:
            wire.validate_reply(dict(reply, refusal=leaked))
        self.assertEqual(raised.exception.code, "invalid_refusal")
        self.assertNotIn("sk-live", json.dumps(reply))

    def test_actuator_reason_is_preserved_over_an_adapter_literal(self):
        item = oracle(self.fixture, "O01")
        decision = select(self.fixture, item["stimulus"])
        self.assertEqual(wire.field_mismatches(decision, item["expected"]), {})
        self.assertEqual(decision.literal, wire.ACTUATOR_REASON)
        self.assertEqual(decision.retry, "never")


class SwapNegativeTests(unittest.TestCase):
    """POOL_TIMEOUT and EVIDENCE_MISSING share status/rc; only the code differs."""

    @classmethod
    def setUpClass(cls):
        cls.fixture = load_fixture()
        cls.swap = cls.fixture["negatives"]["lease_evidence_swap"]

    def test_swapped_codes_keep_status_and_rc_so_only_the_code_check_fails(self):
        stages = dict(self.swap["stages"])
        staged = [item for item in self.fixture["vectors"] if "stage_key" in item]
        self.assertEqual(self.swap["vectors"], [item["id"] for item in staged])
        self.assertEqual(set(stages.values()), {item["expected"]["code"] for item in staged})
        self.assertEqual(
            len({(item["expected"]["status"], item["expected"]["rc"]) for item in staged}), 1
        )
        for identifier in self.swap["vectors"]:
            item = vector(self.fixture, identifier)
            with self.subTest(vector=identifier):
                decision = select(self.fixture, item["stimulus"], stages=stages)
                mismatches = wire.field_mismatches(decision, item["expected"])
                self.assertEqual(sorted(mismatches), self.swap["differing_fields"])
                self.assertEqual(decision.code, stages[item["stage_key"]])
                self.assertNotEqual(decision.code, item["expected"]["code"])
                self.assertEqual(decision.status, item["expected"]["status"])
                self.assertEqual(decision.rc, item["expected"]["rc"])
                self.assertEqual(decision.literal, item["expected"]["literal"])
                self.assertEqual(decision.upstream_rc, item["expected"]["upstream_rc"])

    def test_the_unswapped_table_still_matches(self):
        for identifier in self.swap["vectors"]:
            item = vector(self.fixture, identifier)
            with self.subTest(vector=identifier):
                self.assertEqual(
                    wire.field_mismatches(select(self.fixture, item["stimulus"]), item["expected"]),
                    {},
                )

    def test_a_label_missing_a_field_is_not_compared_as_null(self):
        item = vector(self.fixture, "V07")
        decision = select(self.fixture, item["stimulus"], stages=dict(self.swap["stages"]))
        self.assertEqual(
            sorted(wire.field_mismatches(decision, item["expected"])),
            self.swap["differing_fields"],
        )
        for omitted in self.fixture["negatives"]["five_field_labels"]["omitted"]:
            with self.subTest(omitted=omitted):
                label = {k: v for k, v in item["expected"].items() if k not in omitted}
                with self.assertRaises(wire.OutcomeError) as raised:
                    wire.field_mismatches(decision, label)
                self.assertEqual(raised.exception.code, "missing_label")

    def test_stage_map_must_keep_both_keys(self):
        with self.assertRaises(wire.OutcomeError) as raised:
            select(
                self.fixture,
                vector(self.fixture, "V07")["stimulus"],
                stages={"lease_expired": "POOL_TIMEOUT"},
            )
        self.assertEqual(raised.exception.code, "invalid_stage_map")

    def test_a_stage_map_outside_the_incomplete_class_is_rejected(self):
        with self.assertRaises(wire.OutcomeError) as raised:
            select(
                self.fixture,
                vector(self.fixture, "V07")["stimulus"],
                stages={
                    "lease_expired": "POLICY_DENIED",
                    "unknown_evidence": "EVIDENCE_MISSING",
                },
            )
        self.assertEqual(raised.exception.code, "illegal_pairing")


class ConditionTests(unittest.TestCase):
    """An unreadable condition is invalid; it never falls through to a pass."""

    @classmethod
    def setUpClass(cls):
        cls.fixture = load_fixture()
        cls.cases = cls.fixture["negatives"]["condition_values"]

    def test_accepted_values_match_the_module_domain(self):
        for name, accepted in self.cases["accepted"].items():
            with self.subTest(condition=name):
                self.assertEqual(
                    tuple(accepted), wire._CONDITION_VALUES[name]
                )

    def test_contract_words_reach_their_codes(self):
        for case in self.cases["contract_words_to_codes"]:
            with self.subTest(observed=case["observed"]):
                stimulus = json.loads(json.dumps(vector(self.fixture, "V08")["stimulus"]))
                stimulus["observed"] = dict(case["observed"])
                decision = select(self.fixture, stimulus)
                self.assertEqual(decision.code, case["code"])

    def test_unknown_values_are_invalid(self):
        for observed in self.cases["rejected_unknown_values"]:
            with self.subTest(observed=observed):
                with self.assertRaises(wire.OutcomeError) as raised:
                    select(
                        self.fixture,
                        dict(vector(self.fixture, "V11")["stimulus"], observed=observed),
                    )
                self.assertIn(
                    raised.exception.code, ("invalid_observed", "invalid_folded")
                )

    def test_missing_evidence_never_yields_a_pass(self):
        for verdict in ("pass", "unknown"):
            with self.subTest(verdict=verdict):
                stimulus = json.loads(json.dumps(vector(self.fixture, "V11")["stimulus"]))
                stimulus["observed"] = {"folded": {"verdict": verdict}, "evidence": "missing"}
                if verdict == "pass":
                    with self.assertRaises(wire.OutcomeError) as raised:
                        select(self.fixture, stimulus)
                    self.assertEqual(raised.exception.code, "illegal_pairing")
                else:
                    decision = select(self.fixture, stimulus)
                    self.assertEqual(decision.code, "EVIDENCE_MISSING")
                    self.assertEqual((decision.status, decision.rc), ("incomplete", 3))


class DecodeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture = load_fixture()

    def test_unknown_codes_are_invalid_on_decode(self):
        for code in self.fixture["negatives"]["unknown_codes"]:
            with self.subTest(code=code):
                with self.assertRaises(wire.OutcomeError) as raised:
                    wire.outcome_for_code(code)
                self.assertEqual(raised.exception.code, "unknown_code")
                with self.assertRaises(wire.OutcomeError):
                    wire.parse_outcome(code, "usage", 2)

    def test_illegal_pairings_are_rejected(self):
        for case in self.fixture["negatives"]["illegal_pairings"]:
            with self.subTest(case=case):
                with self.assertRaises(wire.OutcomeError) as raised:
                    wire.parse_outcome(case["code"], case["status"], case["rc"])
                self.assertIn(
                    raised.exception.code, ("illegal_pairing", "unknown_code", "unknown_status")
                )

    def test_legal_rows_parse_back_to_themselves(self):
        for row in wire.PRIMARY_OUTCOMES:
            with self.subTest(code=row.code):
                self.assertIs(wire.parse_outcome(row.code, row.status, row.rc), row)

    def test_verify_result_rejects_a_null_binding_at_each_boundary(self):
        item = vector(self.fixture, "V11")
        stimulus = deepcopy(item["stimulus"])
        reply = fixture_reply(self.fixture, item)
        wire.validate_reply(reply)
        case = self.fixture["negatives"]["verify_result"]
        result = dict(reply["data"], **case["null_binding"])
        stimulus["observed"]["result"] = result
        unbound_decision = replace(select(self.fixture, item["stimulus"]), data=None)
        for boundary, check in (
            ("select", lambda: select(self.fixture, stimulus)),
            ("emit", lambda: wire.reply_for(
                unbound_decision, request_id=reply["request_id"], op="verify", data=result,
            )),
            ("decode", lambda: wire.validate_reply(dict(reply, data=result))),
        ):
            with self.subTest(boundary=boundary):
                with self.assertRaises(wire.OutcomeError) as raised:
                    check()
                self.assertEqual(raised.exception.code, case["error"])

    def test_refusal_excludes_data_on_emission_and_decode(self):
        item = vector(self.fixture, "V02")
        decision = select(self.fixture, item["stimulus"])
        reply = fixture_reply(self.fixture, item)
        self.assertIsNone(reply["data"])
        wire.validate_reply(reply)
        case = self.fixture["negatives"]["reply_members"]["refusal_with_data"]
        with self.subTest(boundary="emit"):
            with self.assertRaises(wire.OutcomeError) as raised:
                wire.reply_for(decision, request_id=reply["request_id"], op="verify", data=case["data"])
            self.assertEqual(raised.exception.code, case["emission_error"])
        with self.subTest(boundary="decode"):
            with self.assertRaises(wire.OutcomeError) as raised:
                wire.validate_reply(dict(reply, data=case["data"]))
            self.assertEqual(raised.exception.code, case["decode_error"])

    def test_refusal_record_members_and_placement(self):
        decision = select(self.fixture, vector(self.fixture, "V03")["stimulus"])
        record = decision.refusal
        wire.validate_refusal(record)
        self.assertEqual(set(record), set(wire.REFUSAL_MEMBERS))
        extra = dict(record, extensions={"vp.vision.ext/v1": {}})
        with self.assertRaises(wire.OutcomeError) as raised:
            wire.validate_refusal(extra)
        self.assertEqual(raised.exception.code, "invalid_refusal")
        unknown = dict(record, code="POOL_TIMEOUT_GATE")
        with self.assertRaises(wire.OutcomeError) as raised:
            wire.validate_refusal(unknown)
        self.assertEqual(raised.exception.code, "unknown_code")
        for field, value in (("upstream_rc", "3"), ("upstream_rc", 3.0), ("stage", "")):
            with self.subTest(field=field, value=value):
                with self.assertRaises(wire.OutcomeError):
                    wire.validate_refusal(dict(record, **{field: value}))
        bad_target = dict(record, target={"environment": "fixture", "target_id": "t", "generation": True, "epoch": 0})
        with self.assertRaises(wire.OutcomeError):
            wire.validate_refusal(bad_target)

    def test_refusal_boundary_rejects_a_carried_secret(self):
        decision = select(self.fixture, vector(self.fixture, "V03")["stimulus"])
        leaked = dict(decision.refusal, literal="adapter said token=sk-live-9f8e7d6c5b4a")
        with self.assertRaises(wire.OutcomeError) as raised:
            wire.validate_refusal(leaked)
        self.assertEqual(raised.exception.code, "invalid_refusal")
        missing = dict(decision.refusal, literal="")
        with self.assertRaises(wire.OutcomeError) as raised:
            wire.validate_refusal(missing)
        self.assertEqual(raised.exception.code, "invalid_refusal")

    def test_reply_envelope_boundary(self):
        decision = select(self.fixture, vector(self.fixture, "V02")["stimulus"])
        reply = wire.reply_for(decision, request_id="req-u01-v02", op="verify")
        wire.validate_reply(reply)
        self.assertEqual(set(reply), set(wire.REPLY_MEMBERS))

        cases = self.fixture["negatives"]["reply_members"]
        with self.assertRaises(wire.OutcomeError) as raised:
            wire.validate_reply(dict(reply, **cases["extra"]))
        self.assertEqual(raised.exception.code, "invalid_reply")
        missing = dict(reply)
        del missing["refusal"]
        with self.assertRaises(wire.OutcomeError) as raised:
            wire.validate_reply(missing)
        self.assertEqual(raised.exception.code, "invalid_reply")
        misplaced = dict(reply, refusal=dict(reply["refusal"], **cases["refusal_extra"]))
        with self.assertRaises(wire.OutcomeError) as raised:
            wire.validate_reply(misplaced)
        self.assertEqual(raised.exception.code, "invalid_refusal")
        with self.assertRaises(wire.OutcomeError) as raised:
            wire.validate_reply(dict(reply, status="refused", rc=5))
        self.assertEqual(raised.exception.code, "illegal_pairing")
        with self.assertRaises(wire.OutcomeError) as raised:
            wire.validate_reply(dict(reply, refusal=None, status="refused", rc=5))
        self.assertEqual(raised.exception.code, "illegal_pairing")
        with self.assertRaises(wire.OutcomeError) as raised:
            wire.validate_reply(dict(reply, rc=3.0))
        self.assertEqual(raised.exception.code, "illegal_pairing")
        with self.assertRaises(wire.OutcomeError) as raised:
            wire.validate_reply(dict(reply, status=["refused"]))
        self.assertEqual(raised.exception.code, "illegal_pairing")

    def test_malformed_request_reply_carries_null_identifiers(self):
        item = vector(self.fixture, "V01")
        stimulus = dict(item["stimulus"], envelope={"schema": "vp.vision.request/v1"})
        decision = select(self.fixture, stimulus)
        self.assertEqual(decision.code, "REQUEST_INVALID")
        reply = wire.reply_for(decision, request_id=None, op=None)
        wire.validate_reply(reply)
        self.assertEqual((reply["request_id"], reply["op"]), (None, None))
        self.assertIsNone(reply["refusal"]["request_id"])

    def test_reply_member_order_is_not_semantic(self):
        decision = select(self.fixture, vector(self.fixture, "V02")["stimulus"])
        reply = wire.reply_for(decision, request_id="req-u01-v02", op="verify")
        reordered = {name: reply[name] for name in reversed(wire.REPLY_MEMBERS)}
        wire.validate_reply(reordered)
        refusal = {name: reply["refusal"][name] for name in reversed(wire.REFUSAL_MEMBERS)}
        wire.validate_refusal(refusal)

    def test_unknown_conditions_and_non_callable_verbs_fail_closed(self):
        item = vector(self.fixture, "V07")
        with self.assertRaises(wire.OutcomeError) as raised:
            select(self.fixture, dict(item["stimulus"], observed={"lease_expired": "expired"}))
        self.assertEqual(raised.exception.code, "invalid_observed")
        with self.assertRaises(wire.OutcomeError) as raised:
            wire.select(item["stimulus"]["envelope"], verbs={"verify": "require_questions"}, observed={})
        self.assertEqual(raised.exception.code, "invalid_verbs")
        with self.assertRaises(wire.OutcomeError) as raised:
            select(self.fixture, dict(item["stimulus"], observed={"capability": {"required": "ui.act"}}))
        self.assertEqual(raised.exception.code, "invalid_capability")

    def test_reply_extensions_use_the_injected_negotiator(self):
        decision = select(self.fixture, vector(self.fixture, "V11")["stimulus"])
        cases = self.fixture["negatives"]["extension_cases"]["reply"]
        good = wire.reply_for(
            decision,
            request_id="req-u01-v11",
            op="verify",
            extensions=cases["valid"],
            negotiated=NEGOTIATED,
        )
        wire.validate_reply(good, negotiated=NEGOTIATED)
        self.assertEqual(good["extensions"], cases["valid"])
        for name in ("unknown_key", "unnamespaced_key", "malformed_value"):
            with self.subTest(case=name):
                with self.assertRaises(wire.OutcomeError) as raised:
                    wire.reply_for(
                        decision,
                        request_id="req-u01-v11",
                        op="verify",
                        extensions=cases[name],
                        negotiated=NEGOTIATED,
                    )
                self.assertEqual(raised.exception.code, "invalid_reply")
        with self.assertRaises(wire.OutcomeError) as raised:
            wire.validate_reply(dict(good))
        self.assertEqual(raised.exception.code, "invalid_reply")

    def test_invalid_reply_extension_key_is_refused_even_when_negotiated(self):
        item = vector(self.fixture, "V11")
        decision = select(self.fixture, item["stimulus"])
        invalid = self.fixture["negatives"]["extension_cases"]["reply"]["unnamespaced_key"]
        validators = {key: require_scope for key in invalid}
        reply = fixture_reply(self.fixture, item)
        with self.assertRaises(wire.OutcomeError) as raised:
            wire.validate_reply(dict(reply, extensions=invalid), negotiated=validators)
        self.assertEqual(raised.exception.code, "invalid_negotiator")
        with self.assertRaises(wire.OutcomeError) as raised:
            wire.reply_for(
                decision, request_id=reply["request_id"], op="verify",
                extensions=invalid, negotiated=validators,
            )
        self.assertEqual(raised.exception.code, "invalid_negotiator")

    def test_completed_verify_needs_typed_data_on_emission_and_decode(self):
        for identifier in ("V11", "V12"):
            item = vector(self.fixture, identifier)
            decision = select(self.fixture, item["stimulus"])
            reply = fixture_reply(self.fixture, item)
            wrong_schema = dict(reply["data"], schema="vp.vision.status/v1")
            for malformed in (None, wrong_schema):
                with self.subTest(vector=identifier, data=malformed):
                    with self.assertRaises(wire.OutcomeError) as raised:
                        wire.reply_for(
                            replace(decision, data=malformed), request_id=reply["request_id"],
                            op="verify",
                        )
                    self.assertEqual(raised.exception.code, "illegal_pairing")
                    with self.assertRaises(wire.OutcomeError) as raised:
                        wire.validate_reply(dict(reply, data=malformed))
                    self.assertEqual(raised.exception.code, "illegal_pairing")


class LivePathTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture = load_fixture()

    def test_no_live_origin_can_be_selected(self):
        for origin in ("live", "studio", "provider"):
            with self.subTest(origin=origin):
                with self.assertRaises(wire.LivePathRefused):
                    select(
                        self.fixture,
                        vector(self.fixture, "V11")["stimulus"],
                        origin=origin,
                    )

    def test_a_live_origin_refusal_record_is_still_readable(self):
        decision = select(self.fixture, vector(self.fixture, "V06")["stimulus"])
        record = dict(decision.refusal, origin="live")
        wire.validate_refusal(record)


# A second transcription of the frozen row strings, kept here so the fixture is
# checked against an expectation that neither copy derives from the module's
# stage-diagnostic template nor reads back out of the stimulus.
FROZEN_ROW_LITERALS = {
    "R01": "evidence leg",
    "R02": "lease leg",
    "R03": None,
    "R04": "native pool helper exited",
    "R05": "evidence leg",
    "R06": "lease leg",
    "R07": None,
}
FROZEN_LEG_LITERALS = {
    "R03": ["lease leg timed out"],
    "R07": ["evidence leg timed out", "lease leg timed out"],
}


class IncompletePrimaryRowTests(unittest.TestCase):
    """One primary row for a folded verify (VISION_SDK_CONTRACT.md:153)."""

    @classmethod
    def setUpClass(cls):
        cls.fixture = load_fixture()
        cls.rows = cls.fixture["incomplete_rows"]["rows"]

    def test_rows_match_the_frozen_expectations(self):
        for item in self.rows:
            with self.subTest(row=item["id"], label=item["label"]):
                decision = select(self.fixture, item["stimulus"])
                self.assertEqual(wire.field_mismatches(decision, item["expected"]), {})
                self.assertEqual(decision.stage, item["stage"])
                self.assertEqual([r["code"] for r in decision.leg_refusals], item["leg_codes"])
                self.assertIsNone(decision.job)

    def test_rows_round_trip_through_the_reply_envelope(self):
        for item in self.rows:
            with self.subTest(row=item["id"]):
                expected = item["expected"]
                reply = fixture_reply(self.fixture, item)
                assert_fixture_reply_data(self, self.fixture, item, reply)
                wire.validate_reply(reply)
                self.assertEqual((reply["status"], reply["rc"]), (expected["status"], expected["rc"]))
                if expected["code"] is None:
                    self.assertIsNone(reply["refusal"])
                else:
                    self.assertEqual(reply["refusal"]["code"], expected["code"])
                    self.assertEqual(reply["refusal"]["literal"], expected["literal"])
                    self.assertEqual(reply["refusal"]["upstream_rc"], expected["upstream_rc"])

    def test_expected_strings_are_frozen_independently_of_the_stimulus(self):
        for item in self.rows:
            with self.subTest(row=item["id"]):
                observed, expected = item["stimulus"]["observed"], item["expected"]
                self.assertEqual(expected["literal"], FROZEN_ROW_LITERALS[item["id"]])
                self.assertEqual(
                    len(item["leg_codes"]), len(FROZEN_LEG_LITERALS.get(item["id"], []))
                )
                if "provider" in observed:
                    self.assertEqual(observed["provider"]["literal"], expected["literal"])
                    self.assertEqual(observed["provider"]["upstream_rc"], expected["upstream_rc"])
                else:
                    self.assertNotIn("literal", observed)
                    self.assertNotIn("upstream_rc", observed)
                    self.assertIsNone(expected["upstream_rc"])
                decision = select(self.fixture, item["stimulus"])
                self.assertEqual(
                    (decision.literal, decision.upstream_rc),
                    (FROZEN_ROW_LITERALS[item["id"]], expected["upstream_rc"]),
                )

    def test_a_swapped_stage_map_changes_only_the_code(self):
        swap = self.fixture["negatives"]["lease_evidence_swap"]
        self.assertEqual(len(swap["differing_fields"]), 1)
        for item in self.rows:
            if "stage_key" not in item:
                continue
            with self.subTest(row=item["id"], stage=item["stage_key"]):
                decision = select(self.fixture, item["stimulus"], stages=dict(swap["stages"]))
                self.assertEqual(
                    sorted(wire.field_mismatches(decision, item["expected"])),
                    swap["differing_fields"],
                )
                self.assertEqual(decision.code, swap["stages"][item["stage_key"]])
                self.assertEqual(
                    (decision.status, decision.rc, decision.literal),
                    (item["expected"]["status"], item["expected"]["rc"], FROZEN_ROW_LITERALS[item["id"]]),
                )

    def test_an_omitted_leg_or_an_escaped_exception_fails_the_row(self):
        for item in self.rows:
            # A raising provider and an undecided fold both return a record. An
            # implementation that omits the leg raises here, and a provider error
            # that escapes raises instead of failing this row on its fields.
            with self.subTest(row=item["id"]):
                self.assertIsInstance(select(self.fixture, item["stimulus"]), wire.Decision)
        failing = [item for item in self.rows if item["id"] in FROZEN_LEG_LITERALS][0]
        decision = select(self.fixture, failing["stimulus"])
        retained = [r["code"] for r in decision.leg_refusals]
        self.assertEqual(retained, failing["leg_codes"])
        self.assertEqual(
            [r["literal"] for r in decision.leg_refusals], FROZEN_LEG_LITERALS[failing["id"]]
        )
        self.assertNotEqual(retained[1:], failing["leg_codes"])
        self.assertIsNone(decision.refusal)
        self.assertIsNone(wire.reply_for(decision, request_id="req-u01-r03", op="verify")["refusal"])
        provider = [item for item in self.rows if item["id"] == "R04"][0]
        decision = select(self.fixture, provider["stimulus"])
        self.assertEqual((decision.code, decision.status, decision.rc), ("INTERNAL_ERROR", "error", 3))
        self.assertEqual(decision.literal, FROZEN_ROW_LITERALS[provider["id"]])
        self.assertEqual(decision.upstream_rc, provider["expected"]["upstream_rc"])
        wire.validate_reply(wire.reply_for(decision, request_id="req-u01-r04", op="verify"))


class IsolationTests(unittest.TestCase):
    def test_the_module_comes_from_the_candidate_package(self):
        module_path = Path(wire.__file__).resolve()
        self.assertEqual(
            module_path,
            SDK_ROOT / "viewpoint_vision" / "wire" / "outcomes" / "__init__.py",
        )
        self.assertEqual(wire.PRIMARY_OUTCOMES[0].code, "REQUEST_INVALID")

    def test_no_sibling_lane_is_imported(self):
        self.assertNotIn("viewpoint_vision.wire.encoding", sys.modules)
        source = Path(wire.__file__).read_text(encoding="utf-8")
        self.assertNotIn("wire.encoding", source)
        self.assertNotIn("wire import encoding", source)
        self.assertNotIn("vision_sdk_units", source)

    @unittest.skipIf(os.environ.get(DEPENDENCY_PROBE) == "1", "dependency probe child")
    def test_the_suite_fails_without_the_candidate_module(self):
        probe = (
            "import runpy, sys\n"
            "from pathlib import Path\n"
            "repo_root, test_path = sys.argv[1:3]\n"
            "sys.path.insert(0, str(Path(repo_root) / 'components' / 'vision-sdk'))\n"
            "import viewpoint_vision.wire\n"
            "print('parent-ok')\n"
            "class Block:\n"
            "    def find_spec(self, name, path=None, target=None):\n"
            "        if name == 'viewpoint_vision.wire.outcomes':\n"
            "            raise ModuleNotFoundError(name, name=name)\n"
            "        return None\n"
            "sys.meta_path.insert(0, Block())\n"
            "try:\n"
            "    runpy.run_path(test_path, run_name='__main__')\n"
            "except ImportError as error:\n"
            "    print('blocked', type(error).__name__, error)\n"
            "    raise SystemExit(0)\n"
            "raise SystemExit(3)\n"
        )
        completed = subprocess.run(
            [
                sys.executable,
                "-I",
                "-B",
                "-c",
                probe,
                str(CHECKOUT),
                str(Path(__file__).resolve()),
            ],
            cwd=str(CHECKOUT),
            capture_output=True,
            text=True,
            timeout=120,
            env=dict(os.environ, **{DEPENDENCY_PROBE: "1"}),
        )
        self.assertEqual(completed.returncode, 0, completed.stderr[-2000:])
        self.assertIn("parent-ok", completed.stdout)
        self.assertIn("blocked", completed.stdout)
        self.assertIn("outcomes", completed.stdout)


class NamespacePackageTests(unittest.TestCase):
    """The lane resolves through the injected root as a PEP 420 namespace."""

    @classmethod
    def setUpClass(cls):
        cls.fixture = load_fixture()
        cls.namespace = cls.fixture["namespace"]

    def test_declared_packages_are_pep420_namespaces(self):
        names = self.namespace["packages"]
        self.assertEqual(names, ["viewpoint_vision", "viewpoint_vision.wire"])
        for name in names:
            with self.subTest(package=name):
                module = importlib.import_module(name)
                self.assertTrue(is_namespace_package(module), name)
                expected = SDK_ROOT / Path(*name.split("."))
                self.assertEqual(
                    [
                        Path(entry).resolve()
                        for entry in module.__spec__.submodule_search_locations
                    ],
                    [expected],
                )

    def test_no_init_module_sits_above_the_candidate_lane(self):
        for relative in self.namespace["forbidden_init"]:
            with self.subTest(path=relative):
                self.assertFalse((CHECKOUT / relative).exists(), relative)
        module_path = CHECKOUT / self.namespace["module"]
        self.assertTrue(module_path.is_file())
        self.assertEqual(Path(wire.__file__).resolve(), module_path)

    def test_the_injected_root_is_the_only_supplier_on_the_path(self):
        self.assertIn(str(SDK_ROOT), sys.path)
        suppliers = [
            Path(entry).resolve()
            for entry in sys.path
            if entry and (Path(entry).resolve() / "viewpoint_vision").is_dir()
        ]
        self.assertEqual(suppliers, [SDK_ROOT])
        self.assertEqual(sys.path.count(str(SDK_ROOT)), 1)

    def test_a_regular_package_fails_the_namespace_predicate(self):
        case = self.namespace["negative"]
        self.assertEqual(case["shape"], "regular_package")
        self.assertEqual(Path(wire.__file__).name, "__init__.py")
        self.assertFalse(is_namespace_package(wire))
        marker = CHECKOUT / case["marker"]
        regular = importlib.util.spec_from_file_location(
            "viewpoint_vision",
            marker,
            submodule_search_locations=[str(marker.parent)],
        )
        self.assertEqual(regular.origin, str(marker))
        self.assertFalse(is_namespace_package(importlib.util.module_from_spec(regular)))


if __name__ == "__main__":
    unittest.main(verbosity=2)
