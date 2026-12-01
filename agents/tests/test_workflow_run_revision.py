"""Offline unit tests for the revision pin and the graph rules.

Positive cases pin the canonical form; every negative case changes one variable
of the fixture graph and states the rule it must trip; the edge cases are the
values a canonical form has to refuse before any digest exists.
"""

from __future__ import annotations

import copy
import sys
import unittest
from pathlib import Path

AGENTS_ROOT = Path(__file__).resolve().parents[1]
if str(AGENTS_ROOT) not in sys.path:
    sys.path.insert(0, str(AGENTS_ROOT))
TESTS_ROOT = Path(__file__).resolve().parent
if str(TESTS_ROOT) not in sys.path:
    sys.path.insert(0, str(TESTS_ROOT))

import workflow_run_cases as cases  # noqa: E402

from metaviewer_agents.workflow_run import (  # noqa: E402
    CanonicalError,
    Refusal,
    effect_sha256,
    is_digest,
    jcs_bytes,
    pin_revision,
    revision_sha256,
    step_key,
    strict_json,
    text_sha256,
    validate_graph,
)
from metaviewer_agents.workflow_run.revision import check_start_inputs  # noqa: E402


def codes(graph):
    return [code for code, _ in validate_graph(graph)]


def with_edges(*rewires):
    """A copy of the fixture graph with ``(old, new)`` edge rewires applied."""
    graph = cases.graph()
    for old, new in rewires:
        if old is None:
            graph["edges"].append(new)
            continue
        graph["edges"] = [edge for edge in graph["edges"] if edge != old]
        if new is not None:
            graph["edges"].append(new)
    return graph


def with_nodes(*nodes):
    graph = cases.graph()
    graph["nodes"] = list(graph["nodes"]) + list(nodes)
    return graph


class CanonicalFormTests(unittest.TestCase):
    def test_members_are_sorted_and_nothing_insignificant_is_emitted(self):
        self.assertEqual(jcs_bytes({"b": 1, "a": [True, None]}), b'{"a":[true,null],"b":1}')
        self.assertEqual(jcs_bytes({"text": "nota"}), b'{"text":"nota"}')

    def test_text_is_utf8_rather_than_escaped(self):
        self.assertEqual(jcs_bytes({"t": "caf\u00e9"}), '{"t":"caf\u00e9"}'.encode("utf-8"))

    def test_values_without_a_canonical_form_are_refused(self):
        for value, reason in (
            ({"n": 1.5}, "float"),
            ({"n": 2**53}, "safe integer range"),
            ({"n": float("nan")}, "float"),
            ({"caf\u00e9": 1}, "not ASCII"),
            ({"t": ("a",)}, "tuples"),
            ({"t": b"bytes"}, "not a JSON value"),
            ({"t": "\ud800"}, "unpaired surrogate"),
        ):
            with self.subTest(value=value):
                with self.assertRaises(CanonicalError) as caught:
                    jcs_bytes(value)
                self.assertIn(reason, str(caught.exception))

    def test_strict_parse_refuses_what_json_would_accept_silently(self):
        for document, reason in (
            ('{"a":1,"a":2}', "duplicate object member"),
            ('{"a":NaN}', "NaN is not a JSON value"),
            ('{"a":Infinity}', "Infinity is not a JSON value"),
            ('{"a":1.5}', "is a float"),
            ('{"a":', "malformed JSON"),
        ):
            with self.subTest(document=document):
                with self.assertRaises(CanonicalError) as caught:
                    strict_json(document)
                self.assertIn(reason, str(caught.exception))

    def test_strict_parse_accepts_one_nested_document(self):
        parsed = strict_json('{"a":[1,{"b":null}],"c":true}')
        self.assertEqual(parsed, {"a": [1, {"b": None}], "c": True})

    def test_strict_parse_refuses_an_oversized_document(self):
        with self.assertRaises(CanonicalError) as caught:
            strict_json('{"a":"' + "x" * 64 + '"}', limit=16)
        self.assertIn("over the 16 byte limit", str(caught.exception))

    def test_text_digest_preserves_whitespace_and_line_endings(self):
        self.assertNotEqual(text_sha256("note\n"), text_sha256("note"))
        self.assertNotEqual(text_sha256("note\r\n"), text_sha256("note\n"))
        self.assertTrue(is_digest(text_sha256("note")))


class RevisionPinTests(unittest.TestCase):
    def test_the_fixture_pins_the_published_vector(self):
        self.assertEqual(pin_revision(cases.graph())["revision_sha256"], cases.REVISION_DIGEST)

    def test_pin_returns_the_two_member_revision(self):
        pinned = pin_revision(cases.graph())
        self.assertEqual(set(pinned), {"workflow_id", "revision_sha256"})
        self.assertEqual(pinned["workflow_id"], "wf_release_gate")
        self.assertTrue(is_digest(pinned["revision_sha256"]))

    def test_member_order_is_not_part_of_the_digest(self):
        shuffled = copy.deepcopy(cases.graph())
        for node in shuffled["nodes"]:
            reordered = dict(reversed(list(node.items())))
            node.clear()
            node.update(reordered)
        shuffled["edges"] = [dict(reversed(list(edge.items()))) for edge in shuffled["edges"]]
        self.assertEqual(pin_revision(shuffled)["revision_sha256"], cases.REVISION_DIGEST)
        self.assertEqual(revision_sha256(shuffled), cases.REVISION_DIGEST)

    def test_every_member_is_covered_by_the_digest(self):
        mutations = {
            "instruction": lambda g: g["nodes"][2].__setitem__("instruction", "write nothing"),
            "asset digest": lambda g: g["nodes"][3].__setitem__("sha256", "0" * 64),
            "args": lambda g: g["nodes"][3].__setitem__("args", ["--profile", "debug"]),
            "fixture": lambda g: g["nodes"][7].__setitem__("fixture_ref", "fixture_other"),
            "accepts": lambda g: g["nodes"][8].__setitem__("accepts", "boolean"),
            "declared input": lambda g: g["inputs"].__setitem__("note", "boolean"),
            "defaults": lambda g: g["defaults"]["agent_id"].__setitem__("input", "profile"),
            "edge": lambda g: g["edges"].pop(),
            "workflow": lambda g: g.__setitem__("workflow_id", "wf_other"),
        }
        for label, mutate in mutations.items():
            with self.subTest(member=label):
                graph = cases.graph()
                mutate(graph)
                self.assertNotEqual(revision_sha256(graph), cases.REVISION_DIGEST)

    def test_a_graph_without_a_canonical_form_is_refused(self):
        graph = cases.graph()
        graph["nodes"][2]["instruction"] = 7  # a non-string instruction has no digest
        with self.assertRaises((CanonicalError, Refusal)):
            pin_revision(graph)

    def test_step_key_is_the_pinned_triple(self):
        self.assertEqual(step_key(cases.RUN_ID, "edit", 0),
                         "c912ca2e146c56493e65e74a05c5ae0028de1b5bd76698ba86c8b3775a16bb41")
        self.assertNotEqual(step_key(cases.RUN_ID, "edit", 0), step_key(cases.RUN_ID, "edit", 1))
        self.assertNotEqual(step_key(cases.RUN_ID, "edit", 0), step_key(cases.RUN_ID, "snap", 0))
        self.assertNotEqual(step_key(cases.RUN_ID, "edit", 0), step_key("run_other", "edit", 0))

    def test_step_key_refuses_a_malformed_triple(self):
        for args in (("", "edit", 0), ("run_01j9f4k2", "not an id", 0),
                     ("run_01j9f4k2", "edit", -1), ("run_01j9f4k2", "edit", "0")):
            with self.subTest(args=args):
                with self.assertRaises(CanonicalError):
                    step_key(*args)

    def test_effect_digest_covers_the_closed_preimage(self):
        self.assertEqual(cases.effect_digest(),
                         "25b16ab4049f5331d9d2fbbba8f490944bd0b8a3730625338a8a49c80e48a2f5")
        self.assertEqual(effect_sha256(cases.preimage()), cases.effect_digest())
        missing = cases.preimage()
        del missing["fixture_ref"]
        with self.assertRaises(CanonicalError) as caught:
            effect_sha256(missing)
        self.assertIn("closed", str(caught.exception))
        extra = cases.preimage(approval_id="ap_01j9f4k2")
        with self.assertRaises(CanonicalError):
            effect_sha256(extra)

    def test_effect_digest_changes_with_one_text_byte(self):
        self.assertNotEqual(cases.effect_digest(text_sha256=text_sha256(cases.TEXT + " ")),
                           cases.effect_digest())


class GraphValidationTests(unittest.TestCase):
    def test_the_fixture_graph_satisfies_every_rule(self):
        self.assertEqual(validate_graph(cases.graph()), [])

    def test_each_semantic_rule_refuses_one_change(self):
        cases_by_rule = {
            "dup-id": with_nodes({"id": "gate", "kind": "condition"}),
            "cycle": with_edges(({"from": "tests.done", "to": "gate.start"},
                                 {"from": "ask.approved", "to": "gate.start"})),
            "missing-provider": with_edges(({"from": "draft.answer", "to": "edit.text"}, None)),
            "multi-provider": with_edges((None, {"from": "gate.no", "to": "ask.start"})),
            "type-mismatch": with_edges((None, {"from": "tests.passed", "to": "note.value"})),
            "unreachable": with_nodes({"id": "orphan", "kind": "condition"}),
            "trigger": with_nodes({"id": "kick2", "kind": "trigger", "event": "manual"}),
            "branch": with_edges(({"from": "edit.done", "to": "note.start"},
                                  {"from": "gate.no", "to": "note.start"})),
            "checkpoint-start": with_edges(({"from": "ask.approved", "to": "snap.start"},
                                            {"from": "gate.yes", "to": "snap.start"})),
            "edit-start": with_edges(({"from": "snap.done", "to": "edit.start"},
                                      {"from": "ask.approved", "to": "edit.start"})),
            "unknown-port": with_edges((None, {"from": "tests.passed", "to": "gate.missing"})),
        }
        for rule, graph in cases_by_rule.items():
            with self.subTest(rule=rule):
                self.assertIn(rule, codes(graph))

    def test_a_second_borrow_and_its_slot_rules(self):
        graph = with_nodes({"id": "borrow2", "kind": "slot-open", "backend": "vm",
                            "mode": "attach", "slot_id": {"input": "desk"}})
        graph["edges"].append({"from": "gate.no", "to": "borrow2.start"})
        self.assertEqual(validate_graph(graph), [])
        mismatched = copy.deepcopy(graph)
        mismatched["edges"] = [edge for edge in mismatched["edges"]
                               if edge != {"from": "borrow.slot", "to": "snap.slot"}]
        mismatched["edges"].append({"from": "borrow2.slot", "to": "snap.slot"})
        self.assertIn("checkpoint-slot", codes(mismatched))
        wrong_port = copy.deepcopy(graph)
        wrong_port["edges"] = [edge for edge in wrong_port["edges"]
                               if edge != {"from": "borrow.slot", "to": "ask.slot"}]
        wrong_port["edges"].append({"from": "borrow2.ready", "to": "ask.slot"})
        self.assertIn("slot-source", codes(wrong_port))

    def test_an_approval_that_authorizes_no_edit_is_refused(self):
        graph = cases.graph()
        for node in graph["nodes"]:
            if node["id"] == "edit":
                node["operation"] = "observe"
        self.assertIn("approval-correlation", codes(graph))

    def test_an_edit_that_reads_another_text_is_refused(self):
        graph = with_nodes({"id": "draft2", "kind": "agent", "instruction": "second draft"})
        graph["edges"].extend([{"from": "gate.no", "to": "draft2.start"}])
        graph["edges"] = [edge for edge in graph["edges"]
                          if edge != {"from": "draft.answer", "to": "edit.text"}]
        graph["edges"].append({"from": "draft2.answer", "to": "edit.text"})
        self.assertIn("text-source", codes(graph))

    def test_a_slot_open_that_names_another_input_is_refused(self):
        graph = cases.graph()
        for node in graph["nodes"]:
            if node["id"] == "borrow":
                node["slot_id"] = {"input": "note"}
        self.assertIn("input-ref", codes(graph))

    def test_the_graph_object_is_closed_and_typed(self):
        closed = cases.graph()
        closed["comment"] = "extra"
        self.assertIn("shape", codes(closed))
        self.assertIn("shape", codes(cases.graph_copy(baseRevision="rev_1")))
        self.assertIn("shape", codes(cases.graph_copy(nodes=[])))
        graph = cases.graph()
        graph["nodes"][3]["args"] = ["--profile", 2]
        self.assertIn("shape", codes(graph))
        graph = cases.graph()
        graph["nodes"][7]["operation"] = "paste"
        self.assertIn("shape", codes(graph))
        graph = cases.graph()
        graph["defaults"] = {"agent_id": {"input": "agent"}}
        self.assertIn("shape", codes(graph))

    def test_refusal_code_and_reason_carry_the_first_defect(self):
        with self.assertRaises(Refusal) as caught:
            pin_revision(with_edges(({"from": "tests.done", "to": "gate.start"},
                                     {"from": "ask.approved", "to": "gate.start"})))
        self.assertEqual(caught.exception.code, "INVALID_GRAPH")
        self.assertIn("cycle", caught.exception.reason)
        self.assertIsNone(caught.exception.retry_after)
        self.assertIsNone(caught.exception.next_command)

    def test_start_inputs_are_the_declared_key_set(self):
        graph = cases.graph()
        good = {"desk": "slot_7d1c", "agent": "agent_editor",
                "profile": "perfil2-qemu", "note": "hello"}
        self.assertEqual(check_start_inputs(graph, good), good)
        for bad, reason in (
            ({"desk": "slot_7d1c", "agent": "agent_editor", "note": "hello"},
             "missing 1 declared"),
            (dict(good, extra="x"), "1 undeclared"),
            (dict(good, note=True), "is a string"),
            (dict(good, desk="not an id"), "desk is an Id"),
        ):
            with self.subTest(inputs=bad):
                with self.assertRaises(Refusal) as caught:
                    check_start_inputs(graph, bad)
                self.assertEqual(caught.exception.code, "INVALID_GRAPH")
                self.assertIn(reason, caught.exception.reason)

    def test_start_inputs_refuse_a_non_object(self):
        with self.assertRaises(Refusal) as caught:
            check_start_inputs(cases.graph(), ["desk"])
        self.assertIn("is an object", caught.exception.reason)
        with self.assertRaises(Refusal) as caught:
            check_start_inputs(cases.graph(), {"desk": "slot_7d1c", "agent": "agent_editor",
                                               "profile": "perfil2-qemu", "note": 5})
        self.assertIn("is a string", caught.exception.reason)
        with self.assertRaises(Refusal) as caught:
            check_start_inputs(cases.graph(), {"desk": "slot_7d1c", "agent": "agent_editor",
                                               "profile": "perfil2-qemu", "note": "x", "n": 1})
        self.assertIn("undeclared", caught.exception.reason)


class MalformedGraphTests(unittest.TestCase):
    """A malformed graph is refused, never raised through."""

    def malformed(self):
        bad_id = cases.graph()
        bad_id["nodes"][1]["id"] = ["not", "an", "id"]
        object_end = cases.graph()
        object_end["edges"][0]["to"] = {"node": "borrow"}
        missing_slot = cases.graph()
        missing_slot["nodes"][1]["slot_id"] = {}
        missing_members = cases.graph()
        del missing_members["nodes"][1]["slot_id"]
        return {"id": bad_id, "edge": object_end, "slot": missing_slot,
                "members": missing_members}

    def test_a_malformed_graph_is_refused_with_a_typed_code(self):
        for name, graph in self.malformed().items():
            with self.subTest(graph=name):
                violations = validate_graph(graph)
                self.assertTrue(violations, name)
                with self.assertRaises(Refusal) as caught:
                    pin_revision(graph)
                self.assertEqual(caught.exception.code, "INVALID_GRAPH")

    def test_the_diagnosis_never_repeats_the_supplied_value(self):
        private = "perfil2-qemu/../../home/operator"
        with self.assertRaises(Refusal) as caught:
            check_start_inputs(cases.graph(), cases.inputs(profile=private))
        self.assertNotIn("operator", caught.exception.reason)
        self.assertNotIn("home", caught.exception.reason)

    def test_a_script_asset_is_pinned_to_one_digest(self):
        graph = cases.graph()
        graph["nodes"].append({"id": "again", "kind": "script", "asset_id": "asset_release_gate",
                               "sha256": "0" * 64, "args": [], "target": "run_workspace"})
        codes = [code for code, _ in validate_graph(graph)]
        self.assertIn("asset-pin", codes)


class StableDiagnosisTests(unittest.TestCase):
    """The public refusal does not depend on the process hash seed."""

    def run_seed(self, seed):
        import os
        import subprocess

        script = (
            "import sys\n"
            "sys.path.insert(0, %r)\n"
            "sys.path.insert(0, %r)\n"
            "import workflow_run_cases as cases\n"
            "from metaviewer_agents.workflow_run import Refusal, pin_revision\n"
            "graph = cases.graph()\n"
            "graph['edges'] = [e for e in graph['edges'] if e != {'from': 'gate.yes', 'to': 'ask.start'}]\n"
            "graph['edges'].append({'from': 'snap.done', 'to': 'ask.start'})\n"
            "graph['edges'].append({'from': 'ask.approved', 'to': 'snap.start'})\n"
            "try:\n"
            "    pin_revision(graph)\n"
            "except Refusal as refusal:\n"
            "    print(refusal.reason)\n"
        ) % (str(Path(__file__).resolve().parents[1]),
             str(Path(__file__).resolve().parent))
        environment = dict(os.environ, PYTHONHASHSEED=seed, PYTHONDONTWRITEBYTECODE="1")
        result = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True,
                                env=environment, check=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.strip()

    def test_the_cycle_diagnosis_is_the_same_under_another_hash_seed(self):
        self.assertTrue(self.run_seed("1"))
        self.assertEqual(self.run_seed("1"), self.run_seed("12345"))
        self.assertEqual(self.run_seed("1"), self.run_seed("987654"))


if __name__ == "__main__":
    unittest.main()
