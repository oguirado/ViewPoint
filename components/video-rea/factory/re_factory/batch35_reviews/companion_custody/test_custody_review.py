#!/usr/bin/env python3
"""Review tests for B1 of L10_CONTRACT_FIXTURE_B34 (unit L10_COMPANION_CUSTODY_REPLAY_B35).

Every positive oracle and every negative contrast of the unit's plan section has a test
here, and `test_mutation_matrix_closes` proves each one fails when the review code it
depends on is neutralised. Fixture-only: no capture, capsule, network or provider.
"""

import json
import shutil
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

import review_custody as rc

REPO = rc.repo_root(Path(__file__).resolve().parent)
SURFACE = REPO / rc.SURFACE
RECEIPT = SURFACE / rc.RECEIPT_NAME
EVIDENCE = SURFACE / "evidence"
SOURCE = REPO / rc.CONTRACT_DIR / "test_contract.py"
AUTHORED = {"files": [], "oracles": {}, "negatives": {}, "notes": []}
PRIOR_KEYS = ["unit", "tests_cmd", "files", "oracles", "negatives", "notes"]
PROTOCOLS = ["L9-CONTRACTS", "L9-JOURNAL", "L9-RECONSTRUCT"]
LIVE = "LIVE_EXECUTION_PARKED"
SHAPE = "assembly_receipt_shape"
# [MEASURED] call lines no test of the preserved suite executes, outside the B1 span.
OUTSIDE_B1_LINES = [
    319, 335, 338, 372, 376, 383, 390, 397, 406, 408, 417, 440, 443, 447, 481, 490,
    492, 495, 497, 604, 608, 611, 613, 697, 728, 731, 739, 753, 754, 761, 763, 774,
    804, 808, 810, 812, 824, 840, 842, 844,
]
MEASURED = {}


def setUpModule():
    """Forget the previous suite run's measurements; each run measures afresh, once."""
    MEASURED.clear()


def measured(key, collector):
    """Measure once per suite run; a refusal propagates to the test that asked."""
    if key not in MEASURED:
        MEASURED[key] = collector()
    return MEASURED[key]


def reopened(name):
    """One independently reopened case by name, from this run's measurement."""
    cases = measured("reopen", lambda: rc.collect_reopen(REPO))["cases"]
    for entry in cases:
        if entry["case"] == name:
            return entry
    raise AssertionError(f"the case {name} was not reopened")


def coverage():
    """This run's coverage measurement."""
    return measured("coverage", lambda: rc.collect_coverage(REPO))


def coverage_items():
    """The B1 items by name, from this run's measurement."""
    return {item["item"]: item for item in coverage()["items"]}


def stage_contract(directory):
    """A disposable copy of the six contract inputs under the same relative path."""
    target = Path(directory) / rc.CONTRACT_DIR
    target.mkdir(parents=True)
    for name in rc.INPUT_ORDER:
        shutil.copyfile(REPO / rc.CONTRACT_DIR / name, target / name)
    return Path(directory)


class CompanionCustodyReviewTest(unittest.TestCase):

    def assertRefused(self, code, call, *args, **kwargs):
        try:
            call(*args, **kwargs)
        except rc.ReviewError as error:
            self.assertEqual(error.code, code, str(error))
            return error
        self.fail(f"{code} was not refused")

    def reopen_tampered(self, mutate, revision="HEAD"):
        receipt = rc.build_unit_result(REPO, AUTHORED, {})
        mutate(receipt)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / rc.RECEIPT_NAME
            path.write_bytes(rc.serialize_record(receipt))
            return rc.reopen_embedded(path, REPO, revision)

    # The precondition and the six input pins.

    def test_contract_tree_is_unchanged_since_the_base(self):
        self.assertEqual(rc.require_contract_unchanged(REPO), 0)
        error = self.assertRefused("contract_tree_changed", rc.require_contract_unchanged,
                                   REPO, base=rc.CHANGED_REVISION)
        self.assertEqual(error.rc, 1)

    def test_six_input_pins_match_their_literals(self):
        measured = rc.check_pins(REPO)
        self.assertEqual(list(measured), list(rc.INPUT_ORDER))
        self.assertEqual(len(measured), 6)
        for name, entry in measured.items():
            with self.subTest(pin=name):
                self.assertEqual(entry["sha256"], rc.INPUT_PINS[name])
                self.assertRegex(entry["sha256"], r"^[0-9a-f]{64}$")

    def test_changed_input_byte_is_refused(self):
        for name in rc.INPUT_ORDER:
            with self.subTest(pin=name), tempfile.TemporaryDirectory() as directory:
                staged = stage_contract(directory)
                with open(staged / rc.CONTRACT_DIR / name, "ab") as handle:
                    handle.write(b"\n")
                error = self.assertRefused("input_pin_mismatch", rc.check_pins, staged)
                self.assertIn(name, error.detail)

    def test_missing_input_is_refused(self):
        for name in rc.INPUT_ORDER:
            with self.subTest(pin=name), tempfile.TemporaryDirectory() as directory:
                staged = stage_contract(directory)
                (staged / rc.CONTRACT_DIR / name).unlink()
                error = self.assertRefused("input_absent", rc.check_pins, staged)
                self.assertIn(name, error.detail)

    def test_receipt_preflight_blocks_both_execution_paths(self):
        require_tree = rc.require_contract_unchanged
        read_prior = rc.load_prior

        def altered_prior(key, digest):
            def load_altered(repo, revision="HEAD"):
                return {**read_prior(repo, revision), key: digest}
            return load_altered

        with tempfile.TemporaryDirectory() as directory:
            staged = stage_contract(directory)
            with open(staged / rc.CONTRACT_DIR / "PINS.json", "ab") as handle:
                handle.write(b"\n")
            check_pins = rc.check_pins
            cases = (
                ("contract_tree_changed", "require_contract_unchanged",
                 lambda repo, **options: require_tree(repo, base=rc.CHANGED_REVISION, **options)),
                ("input_pin_mismatch", "check_pins", lambda _repo: check_pins(staged)),
                ("prior_record_pin", "load_prior", altered_prior("blob", "0" * 40)),
                ("prior_record_pin", "load_prior", altered_prior("sha256", "0" * 64)),
            )
            for code, precondition, replacement in cases:
                with (self.subTest(code=code), patch.object(rc, precondition, replacement),
                      patch.object(rc, "collect_coverage") as collect_coverage,
                      patch.object(rc, "run_preserved_command") as run_preserved_command):
                    self.assertRefused(code, rc.main, ["receipt", "--repo", str(REPO)])
                    collect_coverage.assert_not_called()
                    run_preserved_command.assert_not_called()

    def test_complete_input_includes_framing_and_rejects_an_over_cap_bundle(self):
        inputs = rc.pinned_inputs(REPO)
        bundle, components = rc.compile_review_input(REPO, inputs[2])
        report = rc.collect_pins(REPO, inputs)
        self.assertEqual(report["complete_input_bytes"], len(bundle))
        self.assertEqual(report["input_components_bytes"], components)
        self.assertEqual(report["input_framing_bytes"], len(bundle) - sum(components.values()))
        self.assertGreater(report["input_framing_bytes"], 0)
        self.assertGreater(len(bundle), rc.SOURCE_BYTES)
        self.assertLessEqual(len(bundle), 32000)
        with tempfile.TemporaryDirectory() as directory:
            staged = stage_contract(directory)
            prompt = staged / rc.SURFACE / rc.REVIEW_INPUT
            prompt.parent.mkdir(parents=True)
            prompt.write_bytes((REPO / rc.SURFACE / rc.REVIEW_INPUT).read_bytes()
                               + b"x" * (32001 - len(bundle)))
            self.assertRefused("complete_input_over_cap", rc.collect_pins, staged, inputs)

    def test_review_source_pack_measures_24804_bytes(self):
        total = rc.source_pack_bytes(REPO)
        self.assertEqual(total, 24804)
        self.assertEqual(total, rc.SOURCE_BYTES)
        self.assertLessEqual(total, rc.INPUT_CAP_BYTES)
        spans = {f"{start}-{end}": len(rc.read_spans(SOURCE, ((start, end),)))
                 for start, end in rc.REVIEW_SPANS}
        self.assertEqual(spans, {"849-929": 4446, "1089-1108": 1330, "1443-1510": 4201})
        with tempfile.TemporaryDirectory() as directory:
            staged = stage_contract(directory)
            with open(staged / rc.CONTRACT_DIR / "PINS.json", "ab") as handle:
                handle.write(b"\n")
            self.assertEqual(rc.source_pack_bytes(staged), total + 1)

    # The embedded B34 record.

    def test_receipt_builder_embeds_the_complete_prior_record(self):
        receipt = rc.build_unit_result(REPO, AUTHORED, {})
        prior = rc.load_prior(REPO)
        self.assertEqual(rc.serialize_record(receipt["prior_unit_result"]), prior["raw"])
        self.assertEqual(receipt["prior_unit_result"], prior["record"])
        self.assertEqual(list(receipt["prior_unit_result"]), PRIOR_KEYS)
        self.assertEqual(receipt["unit"], rc.UNIT)
        self.assertEqual(receipt["tests_cmd"], prior["record"]["tests_cmd"])
        self.assertEqual(receipt["prior_unit_result_blob"], rc.PRIOR_BLOB)
        self.assertEqual(receipt["prior_unit_result_sha256"], rc.INPUT_PINS[rc.PRIOR_RECORD])

    def test_git_blob_id_is_recomputed_not_trusted(self):
        prior = rc.load_prior(REPO)
        self.assertEqual(prior["blob"], rc.PRIOR_BLOB)
        self.assertEqual(rc.git_blob_id(prior["raw"]), prior["blob"])
        self.assertNotEqual(rc.git_blob_id(prior["raw"] + b"\n"), prior["blob"])

    def test_built_receipt_reopens_against_git(self):
        details = self.reopen_tampered(lambda _receipt: None)
        self.assertEqual(details["unit"], rc.UNIT)
        self.assertEqual(details["prior_unit"], rc.PRIOR_UNIT)
        self.assertEqual(details["prior_keys"], PRIOR_KEYS)
        self.assertEqual(details["prior_bytes"], 23460)
        self.assertEqual(details["prior_blob"], rc.PRIOR_BLOB)
        self.assertEqual(details["prior_sha256"], rc.INPUT_PINS[rc.PRIOR_RECORD])
        self.assertEqual(details["tests_cmd"], rc.load_prior(REPO)["record"]["tests_cmd"])

    def test_receipt_with_another_unit_is_refused(self):
        self.assertRefused("receipt_unit", self.reopen_tampered,
                           lambda receipt: receipt.__setitem__("unit", "L10_OTHER_UNIT"))

    def test_receipt_without_the_prior_record_is_refused(self):
        self.assertRefused("prior_record_absent", self.reopen_tampered,
                           lambda receipt: receipt.pop("prior_unit_result"))

    def test_embedded_record_with_a_dropped_key_is_refused(self):
        self.assertRefused("prior_record_bytes", self.reopen_tampered,
                           lambda receipt: receipt["prior_unit_result"].pop("notes"))

    def test_embedded_record_with_permuted_key_order_is_refused(self):
        def permute(receipt):
            record = receipt["prior_unit_result"]
            receipt["prior_unit_result"] = {key: record[key] for key in reversed(list(record))}
        self.assertRefused("prior_record_bytes", self.reopen_tampered, permute)

    def test_embedded_record_with_an_edited_value_is_refused(self):
        def edit(receipt):
            notes = receipt["prior_unit_result"]["notes"]
            notes[-1] = notes[-1] + " "
        self.assertRefused("prior_record_bytes", self.reopen_tampered, edit)

    def test_receipt_with_a_wrong_prior_blob_is_refused(self):
        self.assertRefused("prior_record_blob", self.reopen_tampered,
                           lambda receipt: receipt.__setitem__("prior_unit_result_blob", "f" * 40))

    def test_receipt_with_a_wrong_prior_sha256_is_refused(self):
        self.assertRefused("prior_record_sha256", self.reopen_tampered,
                           lambda receipt: receipt.__setitem__("prior_unit_result_sha256", "e" * 64))

    def test_prior_record_at_an_unpinned_revision_is_refused(self):
        self.assertRefused("prior_record_pin", self.reopen_tampered, lambda receipt: None,
                           revision=rc.CHANGED_REVISION)

    def test_receipt_with_an_edited_tests_cmd_is_refused(self):
        self.assertRefused("tests_cmd_not_verbatim", self.reopen_tampered,
                           lambda receipt: receipt.__setitem__("tests_cmd", receipt["tests_cmd"] + " "))

    # The B1 cases, reopened on receipts this review writes itself.

    def test_positive_case_reopens_with_credit_false(self):
        observed = reopened("positive")["observed"]
        self.assertEqual(observed["outcome"], "RETURN")
        self.assertIs(observed["credit"], False)
        self.assertEqual(observed["reason"], "fixture_origin_no_credit")
        self.assertEqual(observed["fixture_receipts"], PROTOCOLS)

    def test_missing_repin_cases_reopen_as_refused(self):
        for name in ("repin_omitted", "repin_empty_map", "repin_not_a_map"):
            with self.subTest(case=name):
                self.assertEqual(reopened(name)["observed"],
                                 {"outcome": "REJECT", "code": "assembly_repin_absent"})
        for name in ("repin_partial_map", "repin_foreign_key"):
            with self.subTest(case=name):
                self.assertEqual(reopened(name)["observed"],
                                 {"outcome": "REJECT", "code": "assembly_repin_mismatch"})

    def test_mismatched_repin_cases_reopen_as_refused(self):
        for name in ("repin_stale_digest", "repin_uppercase_digest", "repin_respaced_bytes",
                     "repin_canonical_digest_is_not_the_bytes"):
            with self.subTest(case=name):
                self.assertEqual(reopened(name)["observed"],
                                 {"outcome": "REJECT", "code": "assembly_repin_mismatch"})
        facts = reopened("repin_respaced_bytes")["facts"]
        self.assertTrue(facts["raw_moved"])
        self.assertTrue(facts["canonical_stable"])
        self.assertTrue(reopened("repin_canonical_digest_is_not_the_bytes")["facts"][
            "repins_differ_from_bytes"])

    def test_live_origin_cases_reopen_as_parked(self):
        for name in ("live_origin", "promotion_true", "receiving_tree_origin", "reviewer_probe",
                     "live_before_the_accept_verdict", "one_live_receipt_among_fixtures"):
            with self.subTest(case=name):
                self.assertEqual(reopened(name)["observed"], {"outcome": "REJECT", "code": LIVE})

    def test_every_reopened_case_agrees_with_its_expectation(self):
        cases = measured("reopen", lambda: rc.collect_reopen(REPO))["cases"]
        module = rc.load_contract_module(REPO)
        pins = json.loads((REPO / rc.CONTRACT_DIR / "PINS.json").read_bytes())
        self.assertEqual(len(cases), 28)
        self.assertEqual(len(cases), len(rc.probe_cases(module, pins)))
        self.assertEqual(len({case["case"] for case in cases}), 28)
        self.assertEqual([case for case in cases if not case["agrees"]], [])

    def test_wrong_pin_table_decision_disagrees(self):
        module = rc.load_contract_module(REPO)
        assembly_credit = module.assembly_credit
        for change in ({"reason": "incorrect"}, {"fixture_receipts": []}, {"credit": 0},
                       {"repins": {}}, {"receipts": {}}):
            def wrong_pin_table(*args, **kwargs):
                result = assembly_credit(*args, **kwargs)
                if "coordinates" not in kwargs:
                    return {**result, **change}
                return result

            with (self.subTest(change=change),
                  patch.object(module, "assembly_credit", wrong_pin_table)):
                report = rc.collect_reopen(REPO)
                self.assertIs(report["all_agree"], False)
                self.assertEqual([case["case"] for case in report["cases"] if not case["agrees"]],
                                 ["receipts_declared_by_the_pin_table"])

    def test_module_has_no_credit_true_literal(self):
        self.assertEqual(rc.credit_literals(SOURCE.read_bytes()), [{"line": 922, "value": False}])
        for entry in measured("reopen", lambda: rc.collect_reopen(REPO))["cases"]:
            if entry["observed"]["outcome"] == "RETURN":
                with self.subTest(case=entry["case"]):
                    self.assertIs(entry["observed"]["credit"], False)

    def test_independent_receipts_differ_from_the_reviewed_writer(self):
        module = rc.load_contract_module(REPO)
        pins = json.loads((REPO / rc.CONTRACT_DIR / "PINS.json").read_bytes())
        with tempfile.TemporaryDirectory() as directory:
            own = rc.write_independent_receipts(directory, module)
            reviewed = module.write_receipts(Path(directory) / "reviewed")
            self.assertNotEqual(set(own.values()), set(reviewed.values()))
            decision = module.assembly_credit(directory, pins, coordinates=own,
                                              repins=rc.independent_repins(directory, own))
            self.assertIs(decision["credit"], False)

    # The preserved suite, traced: what B1's own tests reach.

    def test_preserved_suite_runs_45_green_under_the_tracer(self):
        trace = rc.trace_suite(REPO)
        self.assertEqual((trace["ran"], trace["rc"], trace["failed"]), (45, 0, []))
        self.assertTrue(trace["outside_tests"])

    def test_b1_report_is_bound_to_the_test_digest(self):
        items = coverage()["items"]
        self.assertEqual([item["item"] for item in items], [entry[0] for entry in rc.B1_ITEMS])
        for item in items:
            with self.subTest(item=item["item"]):
                self.assertEqual(item["digest"], rc.INPUT_PINS["test_contract.py"])
                self.assertEqual(item["positive_test"], "test_assembly_reopens_and_repins_receipts")
                self.assertEqual(item["positive_test_line_unexecuted"], [])
                self.assertTrue(item["positive_test_line"])

    def test_b1_refusal_calls_and_their_adverse_test_lines(self):
        items = coverage_items()

        def refusal(item):
            return sorted(call["line"] for call in item["refusal_call"])

        def adverse(item):
            return [entry["line"] for entry in item["adverse_test_line"]]

        custody = items["fixture_only_custody"]
        self.assertEqual(refusal(custody), [905])
        self.assertEqual(custody["refusal_call"][0]["executed_by"],
                         ["test_assembly_live_receipt_parked"])
        self.assertEqual([(entry["line"], entry["code"], entry["def_line"])
                          for entry in custody["adverse_test_line"]], [(1501, "LIVE_GATE", 1495)])
        self.assertEqual(custody["adverse_test_line"][0]["code_value"], LIVE)
        self.assertEqual(custody["refusal_call"][0]["code_value"], LIVE)
        self.assertEqual(custody["adverse_test_line_outside_review_spans"], [])
        repins = items["repins_for_every_receipt"]
        self.assertEqual(refusal(repins), [912, 915, 919])
        self.assertEqual(adverse(repins), [1468, 1470, 1474, 1483, 1492])
        self.assertEqual(repins["adverse_test_line_outside_review_spans"], [])
        declared = items["declared_receipts"]
        self.assertEqual(refusal(declared), [853, 861, 897, 900, 910])
        self.assertEqual(adverse(declared), [1447, 1449, 1453, 1460, 1462, 1508])
        self.assertEqual([(entry["line"], entry["def_line"])
                          for entry in declared["adverse_test_line_outside_review_spans"]],
                         [(1528, 1511)])
        credit = items["credit_false"]
        self.assertEqual(refusal(credit), [])
        self.assertEqual(credit["static"], [{"line": 922, "value": False}])
        for name, item in items.items():
            with self.subTest(item=name):
                if name == "fixture_receipt_schema":
                    self.assertEqual([call["line"] for call in item["uncovered_call"]], [872, 874])
                else:
                    self.assertEqual(item["uncovered_call"], [])

    def test_b1_uncovered_calls_are_the_two_receipt_type_checks(self):
        item = coverage_items()["fixture_receipt_schema"]
        self.assertEqual([call["line"] for call in item["refusal_call"]], [865, 867, 869, 872, 874])
        executed = {call["line"]: call["executed_by"] for call in item["refusal_call"]}
        self.assertEqual(executed[867], ["test_assembly_coordinate_shape_refused"])
        self.assertEqual(executed[869], ["test_assembly_receipt_schema_refused"])
        self.assertEqual(executed[872], [])
        self.assertEqual(executed[874], [])
        self.assertEqual(item["adverse_test_line"], [])
        self.assertTrue(item["adverse_test_line_note"].startswith("AUSENTE"))
        self.assertEqual([(entry["line"], entry["def_line"])
                          for entry in item["adverse_test_line_outside_review_spans"]],
                         [(1537, 1511), (1551, 1540)])
        self.assertEqual([(call["line"], call["code"]) for call in item["uncovered_call"]],
                         [(872, SHAPE), (874, SHAPE)])
        self.assertEqual(item["positive_test_line"], [1095])
        tests = coverage()["assembly_tests"]
        for name in ("test_assembly_coordinate_shape_refused", "test_assembly_receipt_schema_refused"):
            with self.subTest(test=name):
                self.assertFalse(tests[name]["inside_review_spans"])
        self.assertEqual(len(tests), 10)
        self.assertEqual(sorted(name for name, entry in tests.items()
                                if entry["inside_review_spans"]), [
            "test_assembly_absent_receipt_refused", "test_assembly_declares_no_receipt",
            "test_assembly_live_receipt_parked", "test_assembly_receipt_not_accepted_refused",
            "test_assembly_reopens_and_repins_receipts", "test_assembly_repin_absent_refused",
            "test_assembly_repin_mismatch_refused"])

    def test_uncovered_calls_in_the_contract_span_are_reopened_here(self):
        uncovered = coverage()["uncovered_call_in_contract_span"]
        self.assertEqual([entry["line"] for entry in uncovered], [872, 874])
        self.assertEqual(uncovered[0]["reopened_by"], ["accepted_not_a_verdict_type"])
        self.assertEqual(uncovered[1]["reopened_by"],
                         ["origin_not_text", "promotion_not_a_verdict_type"])
        for entry in uncovered:
            with self.subTest(line=entry["line"]):
                self.assertEqual(entry["text"],
                                 'raise ContractError("assembly_receipt_shape", protocol)')
                for name in entry["reopened_by"]:
                    case = reopened(name)
                    self.assertTrue(case["agrees"], name)
                    self.assertEqual(case["observed"], {"outcome": "REJECT", "code": SHAPE})

    def test_uncovered_call_detection_sees_a_missing_case(self):
        sites = {905: ["ContractError"], 919: ["ContractError"], 1000: ["raw_digest"]}
        self.assertEqual(rc.uncovered_sites(sites, {919}), [
            {"line": 905, "callee": ["ContractError"]}, {"line": 1000, "callee": ["raw_digest"]}])
        self.assertEqual(rc.uncovered_sites(sites, {919}, rc.CONTRACT_SPAN),
                         [{"line": 905, "callee": ["ContractError"]}])
        self.assertEqual(rc.uncovered_sites(sites, {905, 919, 1000}), [])

    def test_uncovered_calls_outside_b1_are_recorded_with_their_lines(self):
        outside = coverage()["uncovered_call_outside_b1"]
        self.assertEqual([entry["line"] for entry in outside], OUTSIDE_B1_LINES)
        self.assertEqual(len(outside), 40)
        for entry in outside:
            with self.subTest(line=entry["line"]):
                self.assertFalse(rc.CONTRACT_SPAN[0] <= entry["line"] <= rc.CONTRACT_SPAN[1])
                self.assertTrue(entry["function"])
                self.assertTrue(entry["text"])
                self.assertIn("(", entry["text"])
        self.assertEqual([entry["line"] for entry in outside if "ContractError" not in entry["callee"]],
                         [754])

    def test_line_tracer_reports_only_the_traced_file(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "target.py"
            other = Path(directory) / "other.py"
            target.write_text("def traced():\n    value = 1\n    return value + 10\n",
                              encoding="utf-8")
            other.write_text("\n" * 11 + "def untraced():\n    return 2\n", encoding="utf-8")
            namespaces = []
            for path in (other, target):
                namespace = {}
                exec(compile(path.read_bytes(), str(path), "exec"), namespace)
                namespaces.append(namespace)
            seen = set()
            previous = sys.gettrace()
            sys.settrace(rc.line_tracer(str(target), lambda: seen))
            try:
                namespaces[0]["untraced"]()
                value = namespaces[1]["traced"]()
            finally:
                sys.settrace(previous)
        self.assertEqual(value, 11)
        self.assertEqual(seen, {2, 3})

    # The preserved command.

    def test_preserved_full_command_is_green(self):
        result = rc.run_preserved_command(REPO)
        self.assertEqual(result["command"], rc.load_prior(REPO)["record"]["tests_cmd"])
        self.assertEqual((result["rc"], result["ran"], result["ok"]), (0, 45, True))
        self.assertIn("Ran 45 tests", result["log"])

    def test_suite_log_parser_rejects_a_failed_run(self):
        self.assertEqual(rc.parse_suite_log("x\nRan 45 tests in 0.1s\n\nOK\n"),
                         {"ran": 45, "ok": True})
        self.assertEqual(rc.parse_suite_log("Ran 44 tests in 0.1s\n\nFAILED (failures=1)\n"),
                         {"ran": 44, "ok": False})
        self.assertEqual(rc.parse_suite_log("Ran 45 tests in 0.1s\n\nOK (skipped=1)\n")["ok"], False)
        self.assertEqual(rc.parse_suite_log("no summary here\n"), {"ran": None, "ok": False})

    def test_review_tooling_imports_no_live_path(self):
        own = Path(__file__).read_bytes()
        self.assertEqual(rc.live_path_imports(own), [])
        self.assertEqual(rc.live_path_imports(SURFACE.joinpath("review_custody.py").read_bytes()), [])
        self.assertEqual(rc.live_path_imports(b"import socket\nfrom urllib import request\n"),
                         ["socket", "urllib"])
        self.assertEqual(rc.live_path_imports(b"import json, sys\nfrom pathlib import Path\n"), [])

    # The evidence on disk and the receipt.

    def test_evidence_files_match_a_fresh_measurement(self):
        fresh = {
            "pins.json": measured("pins", lambda: rc.collect_pins(REPO)),
            "reopen.json": measured("reopen", lambda: rc.collect_reopen(REPO)),
            "coverage.json": coverage(),
            "trace.json": {"schema": "rea.re_factory.batch35.companion_custody.trace/v1",
                           "unit": rc.UNIT, **rc.trace_suite(REPO)},
        }
        for name, document in fresh.items():
            with self.subTest(evidence=name):
                self.assertEqual(json.loads((EVIDENCE / name).read_bytes()), document)
        if rc._MATRIX_DEPTH[0] == 0:
            self.assertEqual(json.loads((EVIDENCE / "mutation.json").read_bytes()),
                             rc.mutation_closure(sys.modules[__name__]))
        self.assertEqual(rc.parse_suite_log((EVIDENCE / rc.TRANSCRIPT).read_text(
            encoding="utf-8")), {"ran": 45, "ok": True})
        self.assertEqual((EVIDENCE / rc.RUN_STATUS).read_text(encoding="ascii").strip(), "0")

    def test_surface_inventory_ignores_untracked_files(self):
        with tempfile.TemporaryDirectory(dir=SURFACE) as directory:
            for name in ("scratch.log", "scratch.txt"):
                (Path(directory) / name).write_bytes(b"untracked")
            paths = rc.surface_files(REPO)
            self.assertIn(str(rc.SURFACE / rc.RECEIPT_NAME), paths)
            self.assertEqual(rc.surface_files(REPO, receipt=False),
                             [name for name in paths if name != str(rc.SURFACE / rc.RECEIPT_NAME)])
            for name in paths:
                self.assertFalse((REPO / name).is_relative_to(directory))

    def test_receipt_lists_every_surface_file(self):
        receipt = json.loads(RECEIPT.read_bytes())
        self.assertEqual(receipt["files"], rc.surface_files(REPO))
        self.assertIn(str(rc.SURFACE / rc.RECEIPT_NAME), receipt["files"])

    def test_receipt_review_section_is_digest_bound(self):
        receipt = json.loads(RECEIPT.read_bytes())
        review = receipt["review"]
        self.assertEqual(review["by_digest"], rc.INPUT_PINS)
        pins = measured("pins", lambda: rc.collect_pins(REPO))
        self.assertEqual(review["oid"], pins["contract_unchanged_since"]["oid"])
        self.assertEqual(review["source_bytes"], pins["source_pack_bytes"])
        self.assertEqual(review["complete_input_bytes"], pins["complete_input_bytes"])
        self.assertEqual(review["complete_input_sha256"], pins["complete_input_sha256"])
        self.assertEqual(rc.reopen_embedded(RECEIPT, REPO, review["oid"])["prior_blob"],
                         rc.PRIOR_BLOB)
        self.assertEqual(review["items"], coverage()["items"])
        self.assertEqual(review["uncovered_call_in_contract_span"],
                         coverage()["uncovered_call_in_contract_span"])
        self.assertEqual(review["uncovered_call_outside_b1"],
                         coverage()["uncovered_call_outside_b1"])
        self.assertEqual(review["reopened_cases"], [
            {key: case[key] for key in ("case", "expected", "observed", "agrees")}
            for case in measured("reopen", lambda: rc.collect_reopen(REPO))["cases"]])
        self.assertEqual(review["mutation"], rc.mutation_closure(sys.modules[__name__])["closure"])
        preserved = rc.run_preserved_command(REPO)
        self.assertEqual(review["preserved_command"],
                         {key: preserved[key] for key in ("command", "rc", "ran", "ok")})
        self.assertEqual(sorted(review["evidence_sha256"]), sorted(rc.EVIDENCE))
        for name, digest in review["evidence_sha256"].items():
            with self.subTest(evidence=name):
                self.assertEqual(digest, rc.stream_sha256(EVIDENCE / name))
        self.assertEqual(review["authored_files_sha256"], {
            name: rc.stream_sha256(REPO / name)
            for name in rc.surface_files(REPO, receipt=False)})

    def test_mutation_matrix_closes(self):
        if rc._MATRIX_DEPTH[0]:
            self.skipTest("the matrix cannot close itself from inside")
        closure = rc.mutation_closure(sys.modules[__name__])["closure"]
        self.assertTrue(closure["every_mutation_fails_a_test"], closure["dead_mutations"])
        self.assertTrue(closure["every_test_fails_a_mutation"], closure["unkilled_tests"])
        self.assertEqual(closure["dead_mutations"], [])
        self.assertEqual(closure["unkilled_tests"], [])
        self.assertEqual(closure["exempt"], list(rc.EXEMPT_FROM_CLOSURE))
        self.assertEqual(closure["mutations"], len(rc.mutations()))
        self.assertEqual(closure["tests"], len(rc.test_names(sys.modules[__name__])))
        expected = closure["tests"] - len(closure["exempt"])
        self.assertEqual(closure["baseline"], {"eligible": expected, "passed": expected})

    def test_unrelated_baseline_failure(self):
        class NegativeControl(unittest.TestCase):
            def test_unrelated_failure(self):
                self.fail("unrelated red baseline")

        test_module = types.ModuleType("baseline_negative_control")
        test_module.NegativeControl = NegativeControl
        with patch.object(rc, "mutations") as mutations:
            error = self.assertRefused("baseline_failed", rc.mutation_matrix, test_module)
            self.assertIn("test_unrelated_failure", error.detail)
            mutations.assert_not_called()


if __name__ == "__main__":
    unittest.main()
