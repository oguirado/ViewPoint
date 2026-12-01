"""Round-three probe: the acceptance rows the review found unenforced.

This file is deliberately self-contained. It imports only names the library
published before round three and builds its own graph, receipt and commit, so the
*same* file runs against the parent commit and against the fix. That is what makes
the pair a measurement rather than a claim::

    git archive 59573fe9db1da3b60d2dd86633ae683774d4a391 agents/metaviewer_agents \\
        | tar -x -C target/probe-parent
    cp agents/tests/test_workflow_run_round3.py target/probe-parent/agents/tests/
    python3 -B -m unittest target/probe-parent/agents/tests/test_workflow_run_round3.py   # rc 1
    python3 -B -m unittest agents/tests/test_workflow_run_round3.py                        # rc 0

Every case names one row and one guard, and changes one variable against the
preceding positive control in the same case, so a failure points at the guard that
did not hold rather than at the fixture.
"""

from __future__ import annotations

import base64
import hashlib
import os
import sys
import tempfile
import unittest
from pathlib import Path

AGENTS_ROOT = Path(__file__).resolve().parents[1]
if str(AGENTS_ROOT) not in sys.path:
    sys.path.insert(0, str(AGENTS_ROOT))

from metaviewer_agents.workflow_run import (  # noqa: E402
    Journal,
    Refusal,
    check_commit,
    step_key,
    validate_graph,
)

RUN_ID = "run_01j9f4k2"
AGENT_ID = "agent_editor"
PROFILE_ID = "perfil2-qemu"
SLOT_ID = "slot_7d1c"
CHECKPOINT_REF = "cp_4b90"
FIXTURE_REF = "fixture_guest_edit"
TEXT = "append the release note to the guest buffer\n"
ASSET_SHA256 = "3f8a" * 16


def graph():
    """The specification's node table as one valid graph."""
    return {
        "workflow_id": "wf_release_gate",
        "baseRevision": None,
        "inputs": {"desk": "slot_id", "agent": "agent_id", "profile": "profile_id",
                   "note": "text"},
        "defaults": {"agent_id": {"input": "agent"}, "profile_id": {"input": "profile"}},
        "nodes": [
            {"id": "kick", "kind": "trigger", "event": "manual"},
            {"id": "borrow", "kind": "slot-open", "backend": "vm", "mode": "attach",
             "slot_id": {"input": "desk"}},
            {"id": "draft", "kind": "agent", "instruction": "write a release note from the diff"},
            {"id": "tests", "kind": "script", "asset_id": "asset_release_gate",
             "sha256": ASSET_SHA256, "args": ["--profile", "release"], "target": "run_workspace"},
            {"id": "gate", "kind": "condition"},
            {"id": "ask", "kind": "approval"},
            {"id": "snap", "kind": "checkpoint"},
            {"id": "edit", "kind": "computer-use", "operation": "verified_edit",
             "fixture_ref": FIXTURE_REF},
            {"id": "note", "kind": "output", "accepts": "text"},
            {"id": "verdict", "kind": "output", "accepts": "boolean"},
        ],
        "edges": [
            {"from": "kick.ready", "to": "borrow.start"},
            {"from": "borrow.ready", "to": "draft.start"},
            {"from": "draft.done", "to": "tests.start"},
            {"from": "tests.done", "to": "gate.start"},
            {"from": "tests.passed", "to": "gate.value"},
            {"from": "gate.yes", "to": "ask.start"},
            {"from": "borrow.slot", "to": "ask.slot"},
            {"from": "draft.answer", "to": "ask.text"},
            {"from": "ask.approved", "to": "snap.start"},
            {"from": "borrow.slot", "to": "snap.slot"},
            {"from": "snap.done", "to": "edit.start"},
            {"from": "borrow.slot", "to": "edit.slot"},
            {"from": "snap.checkpoint", "to": "edit.checkpoint"},
            {"from": "draft.answer", "to": "edit.text"},
            {"from": "edit.done", "to": "note.start"},
            {"from": "edit.answer", "to": "note.value"},
            {"from": "gate.no", "to": "verdict.start"},
            {"from": "tests.passed", "to": "verdict.value"},
        ],
    }


def inputs():
    return {"desk": SLOT_ID, "agent": AGENT_ID, "profile": PROFILE_ID, "note": TEXT}


def evidence(kind, payload):
    return {"kind": kind, "sha256": hashlib.sha256(payload).hexdigest(),
            "bytes_base64": base64.b64encode(payload).decode("ascii")}


def receipt(**over):
    base = {
        "run_id": RUN_ID,
        "revision_sha256": "3fa7c830f138e97626506ef67709501840d1275532a9f01f5ddfc7e83bf5c26f",
        "node_id": "edit",
        "attempt_id": "att_01j9f4k2_edit",
        "step_key": step_key(RUN_ID, "edit", 0),
        "agent_id": AGENT_ID,
        "profile_id": PROFILE_ID,
        "grant_ref": "grant_8f21",
        "slot_id": SLOT_ID,
        "binding_generation": "7",
        "checkpoint_ref": CHECKPOINT_REF,
        "status": "done",
        "answer": {"type": "text", "value": TEXT},
        "delivery": "none",
        "evidence": [evidence("effect", b"guest buffer carries the release note")],
    }
    base.update(over)
    return base


def variant(node, **over):
    base = {"node_id": node, "step_key": step_key(RUN_ID, node, 0), "attempt_id": None,
            "slot_id": None, "grant_ref": None, "checkpoint_ref": None,
            "binding_generation": None, "answer": None, "delivery": "none", "evidence": []}
    base.update(over)
    return receipt(**base)


def commit(**over):
    base = {"version": "v1", "receipt": receipt(),
            "control_edges": [{"from": "edit.done", "to": "note.start"}], "deliveries": []}
    base.update(over)
    return base


class ClaimProbeTests(unittest.TestCase):
    """Row: the edit dispatches only under the token that won its claim."""

    def test_no_activation_of_the_edit_enters_the_sender_on_a_bare_claim(self):
        with tempfile.TemporaryDirectory() as directory:
            journal = Journal.open(directory)
            try:
                journal.open_run(RUN_ID, graph(), inputs())
                refused = None
                try:
                    journal.append_claim("edit", 0, "att_01j9f4k2_a")
                except Refusal as refusal:
                    refused = refusal
                self.assertIsNotNone(refused, "a standalone verified-edit claim was accepted")
                self.assertEqual(refused.code, "FORBIDDEN")
                self.assertEqual(journal.claims.get(step_key(RUN_ID, "edit", 0)), None)
            finally:
                journal.close()


class CommitProbeTests(unittest.TestCase):
    """Rows: one destination once, one selection per completion, one status owner."""

    def setUp(self):
        self.graph = graph()

    def test_one_commit_cannot_publish_the_same_output_twice(self):
        publication = {"run_id": RUN_ID, "output_node_id": "note"}
        single = commit(receipt=variant("note", status="done", delivery="pending",
                                        answer={"type": "text", "value": TEXT}),
                        control_edges=[],
                        deliveries=[publication])
        self.assertEqual([problem for problem in check_commit(single, self.graph)], [])
        doubled = commit(receipt=variant("note", status="done", delivery="pending",
                                         answer={"type": "text", "value": TEXT}),
                         control_edges=[],
                         deliveries=[publication, dict(publication)])
        self.assertIn("deliveries", [code for code, _ in check_commit(doubled, self.graph)])

    def test_a_choice_is_committed_by_the_activation_that_made_it(self):
        inherited = commit(receipt=variant("note", status="done", delivery="pending",
                                          answer={"type": "text", "value": TEXT}),
                           control_edges=[{"from": "edit.done", "to": "note.start"}],
                           deliveries=[{"run_id": RUN_ID, "output_node_id": "note"}])
        self.assertIn("control_edges.0",
                      [code for code, _ in check_commit(inherited, self.graph)])

    def test_a_done_trigger_cannot_select_nothing(self):
        blind = commit(receipt=variant("kick", status="done"), control_edges=[], deliveries=[])
        self.assertIn("control-edges", [code for code, _ in check_commit(blind, self.graph)])

    def test_a_waiting_activation_cannot_record_a_choice(self):
        chosen = commit(receipt=variant("gate", status="waiting"),
                        control_edges=[{"from": "gate.yes", "to": "ask.start"}], deliveries=[])
        self.assertIn("control-edges", [code for code, _ in check_commit(chosen, self.graph)])

    def test_only_the_approval_activation_enters_status_approval(self):
        wrong = commit(receipt=variant("gate", status="approval"), control_edges=[], deliveries=[])
        self.assertIn("receipt.status", [code for code, _ in check_commit(wrong, self.graph)])

    def test_one_decision_selection_per_completion(self):
        both = commit(receipt=variant("gate", status="done"),
                      control_edges=[{"from": "gate.yes", "to": "ask.start"},
                                     {"from": "gate.no", "to": "verdict.start"}],
                      deliveries=[])
        self.assertIn("control-edges", [code for code, _ in check_commit(both, self.graph)])


class InputShapeProbeTests(unittest.TestCase):
    """Row: input shape is decided before hashing or dictionary lookup."""

    def test_a_json_array_step_key_is_refused_not_raised(self):
        with tempfile.TemporaryDirectory() as directory:
            journal = Journal.open(directory)
            try:
                journal.open_run(RUN_ID, graph(), inputs())
                malformed = commit(receipt=receipt(step_key=["not", "a", "digest"]))
                with self.assertRaises(Refusal) as caught:
                    journal.append_commit(malformed)
                self.assertEqual(caught.exception.code, "FORBIDDEN")
            finally:
                journal.close()

    def test_a_diagnostic_does_not_echo_an_invalid_profile_input(self):
        broken = graph()
        broken["defaults"] = {"agent_id": {"input": "agent"},
                              "profile_id": {"input": "../../etc/passwd"}}
        codes = [code for code, _ in validate_graph(broken)]
        self.assertIn("input-ref", codes)
        self.assertNotIn("passwd", repr(validate_graph(broken)))


if __name__ == "__main__":
    unittest.main()
