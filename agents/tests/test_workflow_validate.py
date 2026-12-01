"""Offline `mvctl workflow validate` against the published Slice 1 artefacts.

The positive and negative instances are the vendored `vp.workflow.v1` examples,
byte-identical to the pack, and every graph rule of "Graph validation and run
semantics" gets one crafted graph derived from the published valid example by a
single stated change.

Some rules cannot be isolated from each other, because one mandated input port
has one provider. `unreachable` needs a node whose whole provider chain never
reaches the trigger, and a finite graph with every input provided and no
trigger connection necessarily closes a cycle: it is reported with `cycle` or,
when the node simply has no provider, with `missing-provider`. `slot-source`
needs a slot port fed by something other than a borrow, and no other node kind
produces a `slot_id`, so the same graph also reports `type-mismatch` or
`unknown-port`. `branch` and `impossible-join` describe the same unsatisfiable
activation from two sides. In those three cases the crafted graph keeps its
targeted keyword assertion and the test states the overlap instead of pretending
to isolate it.

Six rules carry explicit negative controls, each suppressing exactly one guard in
a private copy of the module source: `MutatedCycleTests` proves the crafted cycle
is accepted without cycle detection, `MutatedJoinTests` does the same for the join
rule against the graph whose two data providers sit under opposite outcomes of one
shared Boolean, and the checkpoint-slot, shared-slot, default-reference and
unknown-endpoint controls each prove their own diagnostic is load-bearing. No
crafted case can pass vacuously.
"""

import asyncio
import contextlib
import copy
import fcntl
import hashlib
import io
import json
import os
from pathlib import Path
import resource
import select
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
import types
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from metaviewer_agents import mvctl, sdk_mcp_server, workflow_validate as wv

SCHEMA_DIR = ROOT / "metaviewer_agents" / "schemas" / "sdk"
EXAMPLES = SCHEMA_DIR / "vp.workflow.v1.examples.json"

# Published example pairs. `vp.workflow_run.v1` is excluded from the root-level
# sweep: its cases target per-record definitions (`Run`, `Receipt`, `Commit`) and
# the operation-bound checks the reference runner applies outside JSON Schema,
# neither of which a root-level schema pass can judge.
# `vp.slot.v1` and `vp.workflow_run.v1` are excluded from this root-level sweep:
# their example cases also target per-record definitions (`Focus`, `Run`,
# `Receipt`, `Commit`) and the operation-bound checks the reference runner applies
# outside JSON Schema. Their schemas are still covered by the keyword and
# reference sweeps below.
ROOT_PAIRS = (
    ("vp.agent.v1", ()),
    ("vp.profile.v1", ()),
    ("vp.workflow.v1", ()),
)


def load_cases():
    return json.loads(EXAMPLES.read_text())["cases"]


def base_graph():
    """The published acceptance-shaped graph: the first valid example."""
    for case in load_cases():
        if case["expect"] == "valid":
            return copy.deepcopy(case["instance"])
    raise AssertionError("no valid example in the vendored examples")


def node(graph, node_id):
    for item in graph["nodes"]:
        if item["id"] == node_id:
            return item
    raise KeyError(node_id)


def rewire(graph, source, target, new_from=None, new_to=None):
    """Replace one edge, asserting it exists exactly once before the change."""
    hits = [
        edge
        for edge in graph["edges"]
        if edge["from"] == source and edge["to"] == target
    ]
    if len(hits) != 1:
        raise AssertionError(f"edge {source} -> {target} appears {len(hits)} times")
    if new_from is not None:
        hits[0]["from"] = new_from
    if new_to is not None:
        hits[0]["to"] = new_to
    return graph


def drop_edge(graph, source, target):
    graph["edges"] = [
        edge
        for edge in graph["edges"]
        if not (edge["from"] == source and edge["to"] == target)
    ]
    return graph


def crafted_dup_id():
    graph = base_graph()
    graph["nodes"].append(copy.deepcopy(node(graph, "plan")))
    return graph


def crafted_unknown_port():
    return rewire(base_graph(), "plan.done", "gate.start", new_from="plan.ghost")


def crafted_type_mismatch():
    return rewire(base_graph(), "build.passed", "gate.value", new_from="build.done")


def crafted_missing_provider():
    return drop_edge(base_graph(), "desk.slot", "edit.slot")


def crafted_multi_provider():
    graph = base_graph()
    graph["edges"].append({"from": "plan.done", "to": "build.start"})
    return graph


def crafted_cycle():
    """A cycle whose every required input keeps exactly one provider.

    The condition reads the script's Boolean result and the script starts from
    the condition's `yes` outcome, so adjacency closes gate -> probe -> gate with
    no second provider anywhere.
    """
    return {
        "workflow_id": "cycle",
        "baseRevision": None,
        "inputs": {"agent": "agent_id", "profile": "profile_id"},
        "defaults": {
            "agent_id": {"input": "agent"},
            "profile_id": {"input": "profile"},
        },
        "nodes": [
            {"id": "start", "kind": "trigger", "event": "manual"},
            {"id": "gate", "kind": "condition"},
            {
                "id": "probe",
                "kind": "script",
                "asset_id": "asset-build-test",
                "sha256": "04978732258be2d5ca80e5746f2c8ede4418d6859c5ebb4497c0b855a64743f1",
                "args": [],
                "target": "run_workspace",
            },
            {"id": "out", "kind": "output", "accepts": "boolean"},
        ],
        "edges": [
            {"from": "start.ready", "to": "gate.start"},
            {"from": "gate.yes", "to": "probe.start"},
            {"from": "probe.passed", "to": "gate.value"},
            {"from": "probe.done", "to": "out.start"},
            {"from": "probe.passed", "to": "out.value"},
        ],
    }


def crafted_unreachable():
    graph = base_graph()
    graph["nodes"].append(
        {"id": "ghost", "kind": "agent", "instruction": "nothing reaches this step"}
    )
    return graph


def crafted_branch():
    return rewire(base_graph(), "edit.done", "out.start", new_from="gate.no")


def crafted_impossible_join():
    return rewire(base_graph(), "edit.done", "out.start", new_from="ask.denied")


def crafted_checkpoint_start():
    return rewire(base_graph(), "ask.approved", "snap.start", new_from="ask.denied")


def crafted_checkpoint_slot():
    graph = base_graph()
    graph["nodes"].append(
        {
            "id": "spare",
            "kind": "slot-open",
            "backend": "vm",
            "mode": "attach",
            "slot_id": {"input": "desk"},
        }
    )
    graph["edges"].append({"from": "desk.ready", "to": "spare.start"})
    return rewire(graph, "desk.slot", "snap.slot", new_from="spare.slot")


def crafted_input_ref():
    graph = base_graph()
    node(graph, "desk")["slot_id"] = {"input": "absent"}
    return graph


def crafted_default_agent_absent():
    """`defaults.agent_id` names no declared input at all."""
    graph = base_graph()
    graph["defaults"]["agent_id"] = {"input": "ghost"}
    return graph


def crafted_default_profile_type():
    """`defaults.profile_id` names a declared input of the wrong type."""
    graph = base_graph()
    graph["defaults"]["profile_id"] = {"input": "agent"}
    return graph


def crafted_two_slots():
    """The published graph plus a second reachable slot-open borrow.

    It is a control, not a defect: a graph may borrow two desks, and nothing
    correlates the unconsumed one. Changing only the provider of `edit.slot` in
    this graph is therefore the single statement that separates the shared-slot
    comparison from every other rule.
    """
    graph = base_graph()
    graph["nodes"].append(
        {
            "id": "desk2",
            "kind": "slot-open",
            "backend": "vm",
            "mode": "attach",
            "slot_id": {"input": "desk"},
        }
    )
    graph["edges"].append({"from": "desk.ready", "to": "desk2.start"})
    return graph


def crafted_edit_slot_rewire():
    """Only `edit.slot` moves to the second borrow; approval and checkpoint stay.

    `desk2.slot` is a real slot-open borrow, so `slot-source` stays quiet, and
    `snap.slot` still agrees with `ask.slot`, so `checkpoint-slot` stays quiet.
    The three correlated ports no longer share one source, which is exactly the
    shared-slot comparison.
    """
    return rewire(crafted_two_slots(), "desk.slot", "edit.slot", new_from="desk2.slot")


def crafted_slot_source():
    """A read whose slot comes from a control port instead of the borrow."""
    return {
        "workflow_id": "slot-source",
        "baseRevision": None,
        "inputs": {"agent": "agent_id", "profile": "profile_id", "desk": "slot_id"},
        "defaults": {
            "agent_id": {"input": "agent"},
            "profile_id": {"input": "profile"},
        },
        "nodes": [
            {"id": "start", "kind": "trigger", "event": "manual"},
            {
                "id": "desk",
                "kind": "slot-open",
                "backend": "vm",
                "mode": "attach",
                "slot_id": {"input": "desk"},
            },
            {
                "id": "look",
                "kind": "computer-use",
                "operation": "observe",
                "fixture_ref": "fixture-status-strip",
            },
            {"id": "out", "kind": "output", "accepts": "text"},
        ],
        "edges": [
            {"from": "start.ready", "to": "desk.start"},
            {"from": "desk.ready", "to": "look.start"},
            {"from": "start.ready", "to": "look.slot"},
            {"from": "look.answer", "to": "out.value"},
            {"from": "look.done", "to": "out.start"},
        ],
    }


def crafted_edit_start():
    return rewire(base_graph(), "snap.done", "edit.start", new_from="ask.approved")


def crafted_text_source():
    graph = base_graph()
    graph["nodes"].append(
        {"id": "plan2", "kind": "agent", "instruction": "propose a different line"}
    )
    graph["edges"].append({"from": "desk.ready", "to": "plan2.start"})
    return rewire(graph, "plan.answer", "ask.text", new_from="plan2.answer")


def crafted_approval_correlation():
    graph = base_graph()
    graph["nodes"].append({"id": "ask2", "kind": "approval"})
    graph["edges"] += [
        {"from": "start.ready", "to": "ask2.start"},
        {"from": "desk.slot", "to": "ask2.slot"},
        {"from": "plan.answer", "to": "ask2.text"},
    ]
    return graph


def crafted_two_triggers():
    graph = base_graph()
    graph["nodes"].append({"id": "second", "kind": "trigger", "event": "manual"})
    return graph


def crafted_output_without_value():
    return drop_edge(base_graph(), "edit.answer", "out.value")


def serialized_deep_edge(depth):
    """Insert a nested edge as JSON text, including root and edge array in depth."""
    graph = base_graph()
    placeholder = "deep edge placeholder"
    graph["edges"][0] = placeholder
    levels = depth - 2
    edge = '{"k":' * levels + "0" + "}" * levels
    return json.dumps(graph).replace(json.dumps(placeholder), edge, 1)


def crafted_disconnected_cycle():
    """Two scripts that start each other where the trigger never arrives."""
    graph = base_graph()
    for name in ("loop1", "loop2"):
        graph["nodes"].append(
            {
                "id": name,
                "kind": "script",
                "asset_id": "asset-build-test",
                "sha256": "04978732258be2d5ca80e5746f2c8ede4418d6859c5ebb4497c0b855a64743f1",
                "args": [],
                "target": "run_workspace",
            }
        )
    graph["edges"] += [
        {"from": "loop1.done", "to": "loop2.start"},
        {"from": "loop2.done", "to": "loop1.start"},
    ]
    return graph


def run_with_closed_reader(argv, payload=b""):
    """Run one entry point whose reading end of the output pipe is closed."""
    read_fd, write_fd = os.pipe()
    os.close(read_fd)
    try:
        return subprocess.run(
            argv,
            cwd=str(ROOT),
            input=payload,
            stdout=write_fd,
            stderr=subprocess.PIPE,
            timeout=120,
        )
    finally:
        os.close(write_fd)


def crafted_incompatible_outcomes():
    """One activation whose data providers sit under opposite outcomes.

    `spare` borrows the desk only when `gate` says yes and `alt` answers only when
    `pick` says no, while both conditions read the same `build.passed` Boolean. The
    approval's control is neutral, so neither data port contradicts the node on
    its own: only the union of the two providers' outcomes does, and no activation
    can hold `build.passed` both true and false.
    """
    graph = base_graph()
    rewire(graph, "gate.yes", "ask.start", "plan.done")
    graph["nodes"] += [
        {
            "id": "spare",
            "kind": "slot-open",
            "backend": "vm",
            "mode": "attach",
            "slot_id": {"input": "desk"},
        },
        {"id": "alt", "kind": "agent", "instruction": "answer only when the second gate is no"},
        {"id": "pick", "kind": "condition"},
    ]
    graph["edges"] += [
        {"from": "plan.done", "to": "pick.start"},
        {"from": "build.passed", "to": "pick.value"},
        {"from": "gate.yes", "to": "spare.start"},
        {"from": "pick.no", "to": "alt.start"},
    ]
    for target in ("ask.slot", "snap.slot", "edit.slot"):
        rewire(graph, "desk.slot", target, "spare.slot")
    for target in ("ask.text", "edit.text"):
        rewire(graph, "plan.answer", target, "alt.answer")
    return graph


def crafted_compatible_outcomes():
    """The accepted control: the text producer sits under the compatible outcome.

    Only the one rewired edge differs from `crafted_incompatible_outcomes`, so a
    verdict difference is attributable to the join rule and nothing else.
    """
    graph = crafted_incompatible_outcomes()
    for edge in graph["edges"]:
        if edge["from"] == "pick.no" and edge["to"] == "alt.start":
            edge["from"] = "pick.yes"
    return graph


def crafted_competing_contradictions():
    """An output whose control and data providers disagree on two Booleans."""
    graph = base_graph()
    graph["nodes"] += [
        {**node(graph, "build"), "id": "bbuild"},
        {"id": "left-no", "kind": "condition"},
        {"id": "right-no", "kind": "condition"},
        {"id": "right-yes", "kind": "condition"},
        {"id": "competing", "kind": "agent", "instruction": "answer on both no outcomes"},
        {"id": "join", "kind": "output", "accepts": "text"},
    ]
    graph["edges"] += [
        {"from": "desk.ready", "to": "bbuild.start"},
        {"from": "plan.done", "to": "left-no.start"},
        {"from": "build.passed", "to": "left-no.value"},
        {"from": "left-no.no", "to": "right-no.start"},
        {"from": "bbuild.passed", "to": "right-no.value"},
        {"from": "gate.yes", "to": "right-yes.start"},
        {"from": "bbuild.passed", "to": "right-yes.value"},
        {"from": "right-no.no", "to": "competing.start"},
        {"from": "right-yes.yes", "to": "join.start"},
        {"from": "competing.answer", "to": "join.value"},
    ]
    return graph


def crafted_unconsumed_checkpoint_start():
    """A checkpoint no edit consumes still has to start from an approval."""
    graph = base_graph()
    graph["nodes"].append({"id": "spare", "kind": "checkpoint"})
    graph["edges"] += [
        {"from": "gate.no", "to": "spare.start"},
        {"from": "desk.slot", "to": "spare.slot"},
    ]
    return graph


def crafted_unconsumed_checkpoint_slot():
    """A checkpoint no edit consumes still has to checkpoint the approved slot."""
    graph = base_graph()
    graph["nodes"] += [
        {"id": "spare", "kind": "checkpoint"},
        {
            "id": "desk2",
            "kind": "slot-open",
            "backend": "vm",
            "mode": "attach",
            "slot_id": {"input": "desk"},
        },
    ]
    graph["edges"] += [
        {"from": "ask.approved", "to": "spare.start"},
        {"from": "desk2.slot", "to": "spare.slot"},
        {"from": "desk.ready", "to": "desk2.start"},
    ]
    return graph


def crafted_second_edit():
    """One approval may not authorize two edits."""
    graph = base_graph()
    graph["nodes"].append(
        {
            "id": "edit2",
            "kind": "computer-use",
            "operation": "verified_edit",
            "fixture_ref": "fixture-note-editor",
        }
    )
    graph["edges"] += [
        {"from": "snap.done", "to": "edit2.start"},
        {"from": "snap.checkpoint", "to": "edit2.checkpoint"},
        {"from": "desk.slot", "to": "edit2.slot"},
        {"from": "plan.answer", "to": "edit2.text"},
    ]
    return graph


def deep_chain(count=1100):
    """A schema-valid acyclic chain of `count` agent nodes feeding one output."""
    graph = {
        "workflow_id": "deep-chain",
        "baseRevision": None,
        "inputs": {"agent": "agent_id", "profile": "profile_id"},
        "defaults": {
            "agent_id": {"input": "agent"},
            "profile_id": {"input": "profile"},
        },
        "nodes": [{"id": "start", "kind": "trigger", "event": "manual"}],
        "edges": [],
    }
    previous = "start.ready"
    for index in range(count):
        graph["nodes"].append(
            {"id": "step" + str(index), "kind": "agent", "instruction": "step"}
        )
        graph["edges"].append({"from": previous, "to": "step" + str(index) + ".start"})
        previous = "step" + str(index) + ".done"
    graph["nodes"].append({"id": "out", "kind": "output", "accepts": "text"})
    graph["edges"] += [
        {"from": "step" + str(count - 1) + ".answer", "to": "out.value"},
        {"from": previous, "to": "out.start"},
    ]
    return graph


def deep_cycle(count=1100):
    """A long reachable cycle: the chain's result decides the gate that starts it.

    Every required input keeps exactly one provider, so the graph reports the
    cycle alone: the entry edge stays on the trigger and the loop closes through
    the condition's `value` port.
    """
    graph = {
        "workflow_id": "deep-cycle",
        "baseRevision": None,
        "inputs": {"agent": "agent_id", "profile": "profile_id"},
        "defaults": {
            "agent_id": {"input": "agent"},
            "profile_id": {"input": "profile"},
        },
        "nodes": [
            {"id": "start", "kind": "trigger", "event": "manual"},
            {"id": "gate", "kind": "condition"},
        ],
        "edges": [{"from": "start.ready", "to": "gate.start"}],
    }
    previous = "gate.yes"
    for index in range(count):
        step = "step" + str(index)
        graph["nodes"].append({"id": step, "kind": "agent", "instruction": "step"})
        graph["edges"].append({"from": previous, "to": step + ".start"})
        previous = step + ".done"
    graph["nodes"] += [
        {
            "id": "probe",
            "kind": "script",
            "asset_id": "asset-build-test",
            "sha256": "04978732258be2d5ca80e5746f2c8ede4418d6859c5ebb4497c0b855a64743f1",
            "args": [],
            "target": "run_workspace",
        },
        {"id": "out", "kind": "output", "accepts": "text"},
    ]
    graph["edges"] += [
        {"from": previous, "to": "probe.start"},
        {"from": "probe.passed", "to": "gate.value"},
        {"from": "probe.done", "to": "out.start"},
        {"from": "step0.answer", "to": "out.value"},
    ]
    return graph


# One crafted graph per rule of "Graph validation and run semantics", each with
# the single stated change from the published valid example.
GRAPH_RULE_CASES = (
    ("dup-id", crafted_dup_id),
    ("unknown-port", crafted_unknown_port),
    ("type-mismatch", crafted_type_mismatch),
    ("missing-provider", crafted_missing_provider),
    ("multi-provider", crafted_multi_provider),
    ("cycle", crafted_cycle),
    ("unreachable", crafted_unreachable),
    ("branch", crafted_branch),
    ("impossible-join", crafted_impossible_join),
    ("checkpoint-start", crafted_checkpoint_start),
    ("checkpoint-slot", crafted_checkpoint_slot),
    ("input-ref", crafted_input_ref),
    ("input-ref", crafted_default_agent_absent),
    ("input-ref", crafted_default_profile_type),
    ("slot-source", crafted_slot_source),
    ("edit-start", crafted_edit_start),
    ("text-source", crafted_text_source),
    ("approval-correlation", crafted_approval_correlation),
    ("approval-correlation", crafted_second_edit),
    ("approval-correlation", crafted_edit_slot_rewire),
    ("impossible-join", crafted_incompatible_outcomes),
    ("checkpoint-start", crafted_unconsumed_checkpoint_start),
    ("checkpoint-slot", crafted_unconsumed_checkpoint_slot),
    ("maxContains", crafted_two_triggers),
    ("missing-provider", crafted_output_without_value),
)


def write_document(directory, name, document):
    path = Path(directory) / (name.replace("/", "_") + ".json")
    path.write_text(json.dumps(document))
    return path


def apply_repair(document, repair):
    """Apply one published repair (`set` or `delete` at a JSON pointer)."""
    graph = copy.deepcopy(document)
    tokens = [token.replace("~1", "/").replace("~0", "~") for token in repair_path(repair)]
    target = graph
    for token in tokens[:-1]:
        target = target[int(token)] if isinstance(target, list) else target[token]
    last = tokens[-1]
    if "delete" in repair:
        if isinstance(target, list):
            del target[int(last)]
        else:
            del target[last]
    else:
        if isinstance(target, list):
            target[int(last)] = repair["value"]
        else:
            target[last] = repair["value"]
    return graph


def repair_path(repair):
    return (repair.get("delete") or repair.get("set")).lstrip("/").split("/")


def run_cli(directory, *flags, timeout=None):
    return subprocess.run(
        [sys.executable, "-m", "metaviewer_agents.mvctl", "workflow", "validate", *flags],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        timeout=timeout,
    )


def run_cli_with_injected_failure(exception, path, target="validate_document"):
    """Run the real CLI with one unexpected failure at its reader or validator.

    The dispatch, parser, reader and exit mapping are the production ones; the
    child replaces only `target`, so the record on stderr is what the verb
    itself emits when that one phase cannot complete.
    """
    replace = {
        "validate_document": "workflow_validate.validate_document = boom",
        "read_document": "workflow_validate.read_document = boom",
    }[target]
    program = (
        "import sys\n"
        "from metaviewer_agents import workflow_validate\n"
        "def boom(*arguments, **keywords):\n"
        f"    raise {exception}('injected boundary failure')\n"
        f"{replace}\n"
        "from metaviewer_agents import mvctl\n"
        "raise SystemExit(mvctl.main(['workflow', 'validate', '--json-arg', "
        f"{str(path)!r}]))\n"
    )
    return subprocess.run(
        [sys.executable, "-B", "-c", program],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        timeout=30,
    )


def run_cli_with_sigint(path, delay):
    """Start the real CLI on `path`, then deliver one real external `SIGINT`."""
    process = subprocess.Popen(
        [
            sys.executable,
            "-B",
            "-m",
            "metaviewer_agents.mvctl",
            "workflow",
            "validate",
            "--json-arg",
            str(path),
        ],
        cwd=str(ROOT),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        time.sleep(delay)
        process.send_signal(signal.SIGINT)
        output, error = process.communicate(timeout=60)
    finally:
        if process.poll() is None:
            process.kill()
    return subprocess.CompletedProcess(
        args=process.args, returncode=process.returncode, stdout=output, stderr=error
    )


def run_cli_with_self_signal(path, target):
    """Run the real CLI and deliver one real `SIGINT` from inside `target`.

    The child replaces only the callable named by `target`, so the signal lands
    in the production reader or validator without a timing race: the kernel
    delivers it, the default handler raises `KeyboardInterrupt`, and the CLI
    boundary is the one under test.
    """
    program = (
        "import os, signal, sys\n"
        "from metaviewer_agents import workflow_validate\n"
        f"real = workflow_validate.{target}\n"
        "def interrupt_once(*arguments, **keywords):\n"
        "    os.kill(os.getpid(), signal.SIGINT)\n"
        "    return real(*arguments, **keywords)\n"
        f"workflow_validate.{target} = interrupt_once\n"
        "from metaviewer_agents import mvctl\n"
        "raise SystemExit(mvctl.main(['workflow', 'validate', '--json-arg', "
        f"{str(path)!r}]))\n"
    )
    return subprocess.run(
        [sys.executable, "-B", "-c", program],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        timeout=60,
    )


def run_cli_with_signal_after_the_verdict(path):
    """Run the real CLI and deliver one real `SIGINT` once the verdict is out.

    The host's stdout wrapper signals after flushing the actual verdict.
    """
    program = (
        "import os, signal, sys\n"
        "class Outlet:\n"
        "    stream = sys.stdout\n"
        "    wrote = False\n"
        "    def write(self, text):\n"
        "        self.wrote = True\n"
        "        return self.stream.write(text)\n"
        "    def flush(self):\n"
        "        self.stream.flush()\n"
        "        if self.wrote:\n"
        "            self.wrote = False\n"
        "            os.kill(os.getpid(), signal.SIGINT)\n"
        "sys.stdout = Outlet()\n"
        "from metaviewer_agents import mvctl\n"
        "raise SystemExit(mvctl.main(['workflow', 'validate', '--json-arg', "
        f"{str(path)!r}]))\n"
    )
    return subprocess.run(
        [sys.executable, "-B", "-c", program],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        timeout=60,
    )


def run_cli_with_repeated_sigint(path, delays):
    """Run the real CLI with a self-signal in the reader and extra signals after.

    The child fills its own stderr pipe before it starts, so the cancellation
    record blocks in the write and the caller's later signals land while the
    handler is still running: exactly the window in which a second `SIGINT` used
    to escape as an interpreter traceback and a signal death.
    """
    program = (
        "import os, signal, sys, threading\n"
        "from metaviewer_agents import workflow_validate\n"
        "def fill():\n"
        "    for _ in range(64):\n"
        "        try:\n"
        "            os.write(2, b'#' * 4095 + b'\\n')\n"
        "        except OSError:\n"
        "            return\n"
        "threading.Thread(target=fill, daemon=True).start()\n"
        "real = workflow_validate.read_document\n"
        "def interrupt_once(*arguments, **keywords):\n"
        "    os.kill(os.getpid(), signal.SIGINT)\n"
        "    return real(*arguments, **keywords)\n"
        "workflow_validate.read_document = interrupt_once\n"
        "from metaviewer_agents import mvctl\n"
        "raise SystemExit(mvctl.main(['workflow', 'validate', '--json-arg', "
        f"{str(path)!r}]))\n"
    )
    process = subprocess.Popen(
        [sys.executable, "-B", "-c", program],
        cwd=str(ROOT),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        for delay in delays:
            time.sleep(delay)
            if process.poll() is not None:
                break
            process.send_signal(signal.SIGINT)
        output, error = process.communicate(timeout=60)
    finally:
        if process.poll() is None:
            process.kill()
    return subprocess.CompletedProcess(
        args=process.args, returncode=process.returncode, stdout=output, stderr=error
    )


def run_launcher_without_closing_stdin():
    """Initialize the real launcher and cancel the idle session it falls back to.

    The initialize reply is read first and no further frame is sent, so the
    signal lands with the session open and the caller's pipe still writable.
    The caller never closes stdin: the process has to leave on its own.
    """
    process = subprocess.Popen(
        [sys.executable, "-B", "-m", "metaviewer_agents.sdk_mcp_server"],
        cwd=str(ROOT),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        process.stdin.write(mcp_frame(mcp_initialize()))
        process.stdin.flush()
        ready, _, _ = select.select([process.stdout], [], [], 8)
        if not ready:
            raise AssertionError("the launcher did not answer initialize")
        initialized = json.loads(process.stdout.readline())
        if initialized.get("id") != 1:
            raise AssertionError("the launcher answered another request first")
        # Let the session settle back into its frame read, so the signal lands
        # on a read that is really parked rather than between two frames.
        time.sleep(0.3)
        process.send_signal(signal.SIGINT)
        try:
            status = process.wait(timeout=8)
        except subprocess.TimeoutExpired:
            # The session did not leave on its own. Record that as a missing
            # status, stop it, and only then drain, so this case cannot hang.
            status = None
            process.kill()
            process.wait(timeout=10)
        output = process.stdout.read()
        error = process.stderr.read()
    finally:
        if process.poll() is None:
            process.kill()
            process.wait(timeout=10)
        for stream in (process.stdin, process.stdout, process.stderr):
            try:
                stream.close()
            except OSError:
                pass
    return subprocess.CompletedProcess(
        args=process.args, returncode=status, stdout=output, stderr=error
    )


def run_launcher_with_sigint(path, delay):
    """Initialize the real launcher, start one validation, then send `SIGINT`.

    The initialize reply is read first, so the signal lands while the session is
    open and the tool call is in flight: the status at exit is the one the stdio
    contract publishes for a cancellation, and no partial reply follows it.
    """
    process = subprocess.Popen(
        [sys.executable, "-B", "-m", "metaviewer_agents.sdk_mcp_server"],
        cwd=str(ROOT),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        process.stdin.write(mcp_frame(mcp_initialize()))
        process.stdin.flush()
        ready, _, _ = select.select([process.stdout], [], [], 8)
        if not ready:
            raise AssertionError("the launcher did not answer initialize")
        initialized = json.loads(process.stdout.readline())
        if initialized.get("id") != 1:
            raise AssertionError("the launcher answered another request first")
        process.stdin.write(mcp_frame(mcp_validate(path)))
        process.stdin.flush()
        time.sleep(delay)
        process.send_signal(signal.SIGINT)
        output, error = process.communicate(timeout=60)
    finally:
        if process.poll() is None:
            process.kill()
    return subprocess.CompletedProcess(
        args=process.args, returncode=process.returncode, stdout=output, stderr=error
    )


def mcp_initialize():
    return {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": sdk_mcp_server.PROTOCOL_VERSION,
            "capabilities": {},
            "clientInfo": {"name": "tests", "version": "1"},
        },
    }


def mcp_validate(path, ident=2):
    return {
        "jsonrpc": "2.0",
        "id": ident,
        "method": "tools/call",
        "params": {"name": "workflow_validate", "arguments": {"json_arg": str(path)}},
    }


def mcp_frame(message):
    return json.dumps(message) + "\n"


def run_mcp(payload, *, timeout=8):
    return subprocess.run(
        [sys.executable, "-B", "-m", "metaviewer_agents.sdk_mcp_server"],
        cwd=str(ROOT),
        input=payload,
        capture_output=True,
        text=True,
        timeout=timeout,
    )


def run_child_throttled(argv, *, first=64, payload=b"", interrupt=False,
                        resume_after=None, watchdog=2):
    """Observe accepted bytes before interrupting or resuming a pipe reader."""
    started = time.monotonic()
    observed = bytearray()
    with subprocess.Popen(
        [sys.executable, "-B", *argv], cwd=ROOT, stdin=subprocess.PIPE,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, pipesize=4096,
        bufsize=0,
    ) as process:
        try:
            process.stdin.write(payload)
            process.stdin.close()
            process.stdin = None
            while len(observed) < first:
                ready, _, _ = select.select([process.stdout], [], [], 5)
                if not ready:
                    raise AssertionError("child did not reach the delivery boundary")
                chunk = os.read(process.stdout.fileno(), first - len(observed))
                if not chunk:
                    raise AssertionError("child exited before the expected short write")
                observed.extend(chunk)
            if interrupt:
                process.send_signal(signal.SIGINT)
            if resume_after is not None:
                time.sleep(resume_after)
                rest, error = process.communicate(timeout=watchdog)
            else:
                process.wait(timeout=watchdog)
                rest, error = process.communicate()
            return process.returncode, bytes(observed) + rest, error, time.monotonic() - started
        except subprocess.TimeoutExpired:
            process.kill()
            rest, error = process.communicate()
            return None, bytes(observed) + rest, error, time.monotonic() - started
        finally:
            if process.poll() is None:
                process.kill()
                process.wait(timeout=5)


def run_with_closed_descriptor(argv, close_fd, payload=None):
    """Start one entry point with a standard descriptor already closed.

    The descriptor is closed by the shell before the interpreter starts, which
    is the condition the caller sees when it passes a closed descriptor to
    `exec`; the interpreter then has no stream object for it at all.
    """
    redirect = f"exec {close_fd}>&-" if close_fd == 1 else f"exec {close_fd}<&-"
    return subprocess.run(
        ["/bin/sh", "-c", f'{redirect}; exec "$@"', "sh", *argv],
        cwd=str(ROOT),
        input=payload if close_fd != 0 else None,
        capture_output=True,
        text=True,
        timeout=60,
    )


def run_launcher_with_injected_failure(
    payload, exception="KeyError", target="call_mcp_tool"
):
    """Serve real frames with one fault injected at `target` in the child.

    The transport is unpatched: the child replaces only the one callable named
    by `target`, so the closed `-32603` record and the session status are the
    launcher's own behaviour under an internal failure.
    """
    replace = {
        "call_mcp_tool": "workflow_validate.call_mcp_tool = boom",
        "validate_document": "workflow_validate.validate_document = boom",
        "tools/list": "sdk_mcp_server.Server.list_tools = boom",
        "serve": "sdk_mcp_server.serve = boom",
    }[target]
    program = (
        "import sys\n"
        "from metaviewer_agents import sdk_mcp_server, workflow_validate\n"
        "def boom(*arguments):\n"
        f"    raise {exception}('injected boundary failure')\n"
        f"{replace}\n"
        "raise SystemExit(sdk_mcp_server.main())\n"
    )
    return subprocess.run(
        [sys.executable, "-B", "-c", program],
        cwd=str(ROOT),
        input=payload,
        capture_output=True,
        text=True,
        timeout=8,
    )


# Every JSON-RPC error, terminal framing refusals included, carries the three
# recovery fields of the published Refusal. QUESTIONS.md Q7 freezes both
# recovery fields when no verified remedy exists, and this offline verb creates
# no `run_id` for a `next_command` to advance.
REASON_ARGUMENTS = "the arguments do not match the published tool schema"
REASON_DOCUMENT = "the document path cannot be read within the input cap"
REASON_TOOL = "the tool name is not published by this server"
REASON_ID = "the request id is outside the published bound"
REASON_FRAME = "the frame is not one newline-terminated JSON record within the byte cap"
REASON_PARSE = "the frame is not one strict JSON value"


def assert_recovery_fields(case, error, code, message, reason):
    """Assert one JSON-RPC error against its published closed shape."""
    case.assertEqual(sorted(error), ["code", "data", "message"])
    case.assertEqual(error["code"], code)
    case.assertEqual(error["message"], message)
    case.assertEqual(
        error["data"],
        {"reason": reason, "retry_after": None, "next_command": None},
    )


# The two published diagnostics of the cancellation and delivery boundaries.
# They are pinned literally here as well, so rewording either one turns its test
# red instead of travelling silently to every caller.
CANCELLED_REASON = "validation was interrupted before a verdict"
UNDELIVERABLE_REASON = "the verdict could not be delivered"
CANCELLED_STATUS = 130


def assert_closed_record(case, payload, code, reason):
    """Assert one closed CLI record with all five published fields.

    `payload` may be bytes or text: the closed-reader cases capture bytes. The
    record must be the only line, so a traceback or a second record cannot ride
    along unnoticed.
    """
    text = payload.decode("utf-8") if isinstance(payload, bytes) else payload
    case.assertNotIn("Traceback", text)
    case.assertNotIn("KeyboardInterrupt", text)
    lines = [line for line in text.splitlines() if line.strip()]
    case.assertEqual(len(lines), 1, text)
    record = json.loads(lines[0])
    case.assertEqual(
        sorted(record), ["code", "next_command", "reason", "retry_after", "verdict"]
    )
    case.assertEqual(record["verdict"], "refuse")
    case.assertEqual(record["code"], code)
    case.assertEqual(record["reason"], reason)
    case.assertIsNone(record["retry_after"])
    case.assertIsNone(record["next_command"])
    return record


class PublishedExampleTests(unittest.TestCase):
    """The vendored positive and negative examples, checked as published."""

    def setUp(self):
        self.cases = load_cases()
        self.directory = tempfile.mkdtemp(prefix="wfv-examples-")

    def test_every_positive_example_validates(self):
        positives = [case for case in self.cases if case["expect"] == "valid"]
        self.assertGreaterEqual(len(positives), 2)
        for case in positives:
            with self.subTest(case=case["case"]):
                path = write_document(self.directory, case["case"], case["instance"])
                result = run_cli(self.directory, "--json-arg", str(path))
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stderr, "")
                reply = json.loads(result.stdout)
                self.assertEqual(reply["schema"], wv.REPLY_SCHEMA)
                self.assertEqual(reply["op"], "workflow_validate")
                self.assertIsNone(reply["request_id"])
                self.assertTrue(reply["ok"])
                self.assertIsNone(reply["error"])
                self.assertEqual(reply["evidence"], [])
                self.assertEqual(
                    sorted(reply["result"]), ["revision_sha256", "workflow_id"]
                )
                self.assertEqual(reply["result"]["workflow_id"], case["instance"]["workflow_id"])
                self.assertRegex(reply["result"]["revision_sha256"], r"\A[a-f0-9]{64}\Z")

    def test_every_negative_example_is_refused_at_its_documented_defect(self):
        negatives = [
            case
            for case in self.cases
            if case["expect"] == "invalid" and "expected_path" in case
        ]
        self.assertGreaterEqual(len(negatives), 2)
        for case in negatives:
            with self.subTest(case=case["case"]):
                path = write_document(self.directory, case["case"], case["instance"])
                result = run_cli(self.directory, "--json-arg", str(path))
                self.assertEqual(result.returncode, 3, result.stderr)
                self.assertEqual(result.stderr, "")
                reply = json.loads(result.stdout)
                self.assertFalse(reply["ok"])
                self.assertIsNone(reply["result"])
                refusal = reply["error"]
                self.assertEqual(
                    sorted(refusal), ["code", "next_command", "reason", "retry_after"]
                )
                self.assertEqual(refusal["code"], "INVALID_GRAPH")
                self.assertTrue(refusal["reason"].startswith("document refused:"))
                self.assertIsNone(refusal["retry_after"])
                # No verified remedy exists for a validation refusal, so
                # QUESTIONS.md Q7 freezes next_command: there is no command to run
                # against a `run_id`, this verb having no run at all.
                self.assertIsNone(refusal["next_command"])
                errors, digest = wv.validate_document(case["instance"])
                self.assertIsNone(digest)
                self.assertIn(
                    (case["expected_path"], case["expected_keyword"]),
                    [(error.path, error.keyword) for error in errors],
                )

    def test_every_negative_example_repair_restores_a_valid_graph(self):
        for case in self.cases:
            if case["expect"] != "invalid" or "repair" not in case:
                continue
            with self.subTest(case=case["case"]):
                repaired = apply_repair(case["instance"], case["repair"])
                errors, digest = wv.validate_document(repaired)
                self.assertEqual(errors, [])
                self.assertRegex(digest, r"\A[a-f0-9]{64}\Z")

    def test_valid_graph_digest_is_stable_across_runs(self):
        graph = base_graph()
        first = wv.canonical_digest(graph)
        second = wv.canonical_digest(copy.deepcopy(graph))
        self.assertEqual(first, second)
        reordered = {key: graph[key] for key in reversed(list(graph))}
        self.assertEqual(wv.canonical_digest(reordered), first)


class GraphRuleTests(unittest.TestCase):
    """One crafted graph per rule, each one stated change from a valid graph."""

    def test_the_published_valid_graph_is_accepted(self):
        errors, digest = wv.validate_document(base_graph())
        self.assertEqual(errors, [])
        self.assertRegex(digest, r"\A[a-f0-9]{64}\Z")

    def test_each_graph_rule_refuses_its_crafted_case(self):
        for expected, build in GRAPH_RULE_CASES:
            with self.subTest(rule=expected, builder=build.__name__):
                errors, digest = wv.validate_document(build())
                self.assertIsNotNone(errors, f"{expected}: a crafted defect was accepted")
                self.assertGreaterEqual(len(errors), 1)
                self.assertIsNone(digest)
                codes = [error.keyword for error in errors]
                self.assertIn(expected, codes, f"{expected} missing from {sorted(set(codes))}")

    def test_graph_rules_report_positions_inside_the_nodes_array(self):
        errors, _ = wv.validate_document(crafted_multi_provider())
        self.assertTrue(errors)
        for error in errors:
            self.assertTrue(error.path.startswith("/nodes/"), error.path)
            self.assertRegex(error.path.split("/")[2], r"\A[0-9]+\Z")
        # Every node-local defect of every rule addresses the array by position:
        # a declared node id is not a JSON pointer into an array.
        for expected, build in GRAPH_RULE_CASES:
            with self.subTest(rule=expected):
                for error in wv.validate_document(build())[0]:
                    if error.path.startswith("/nodes/"):
                        self.assertRegex(
                            error.path.split("/")[2], r"\A[0-9]+\Z", error.path
                        )

    def test_crafted_cases_are_refused_by_the_cli_with_the_invalid_document_code(self):
        directory = tempfile.mkdtemp(prefix="wfv-rules-")
        for expected, build in GRAPH_RULE_CASES:
            with self.subTest(rule=expected):
                path = write_document(directory, expected, build())
                result = run_cli(directory, "--json-arg", str(path))
                self.assertEqual(result.returncode, 3, result.stdout + result.stderr)
                reply = json.loads(result.stdout)
                self.assertEqual(reply["error"]["code"], "INVALID_GRAPH")
                self.assertIn(expected, reply["error"]["reason"] + json.dumps(reply))


class DeterminismTests(unittest.TestCase):
    def test_repeated_validation_returns_an_identical_error_list(self):
        graph = crafted_multi_provider()
        first = wv.validate_document(graph)[0]
        second = wv.validate_document(copy.deepcopy(graph))[0]
        self.assertEqual([error.as_json() for error in first],
                         [error.as_json() for error in second])

    def test_errors_are_ordered_by_position_not_by_discovery(self):
        graph = base_graph()
        graph["nodes"] = [{"id": "start", "kind": "trigger", "event": "manual"}]
        graph["edges"] = []
        for index in range(12):
            pad = {"id": f"pad{index}", "kind": "agent", "instruction": "pad"}
            if index in (1, 9):
                pad["note"] = "undeclared"
            graph["nodes"].append(pad)
            graph["edges"].append({"from": "start.ready", "to": f"pad{index}.start"})
        errors = wv.validate_document(graph)[0]
        paths = [error.path for error in errors if error.keyword == "additionalProperties"]
        # Array positions 2 and 10, ordered numerically: a lexical sort of the
        # pointers would put /nodes/10/note first.
        self.assertEqual(paths, ["/nodes/2", "/nodes/10"])
        self.assertLess("/nodes/10", "/nodes/2")

    def test_repeated_cli_calls_print_identical_bytes(self):
        directory = tempfile.mkdtemp(prefix="wfv-stable-")
        path = write_document(directory, "stable", base_graph())
        first = run_cli(directory, "--json-arg", str(path))
        second = run_cli(directory, "--json-arg", str(path))
        self.assertEqual(first.stdout, second.stdout)
        self.assertEqual(first.returncode, second.returncode)


class CliContractTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.mkdtemp(prefix="wfv-cli-")

    def assert_usage_refusal(self, result):
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertEqual(result.stdout, "")
        record = json.loads(result.stderr)
        self.assertEqual(
            sorted(record), ["code", "next_command", "reason", "retry_after", "verdict"]
        )
        self.assertEqual(record["verdict"], "refuse")
        self.assertIn(record["code"], ("usage_error", "input_error"))
        self.assertTrue(record["reason"])
        self.assertIsNone(record["retry_after"])
        self.assertIsNone(record["next_command"])
        self.assertNotIn("Traceback", result.stderr + result.stdout)

    def test_missing_document_flag_is_a_usage_refusal(self):
        self.assert_usage_refusal(run_cli(self.directory))

    def test_unlisted_workflow_verb_is_a_usage_refusal(self):
        result = subprocess.run(
            [sys.executable, "-m", "metaviewer_agents.mvctl", "workflow", "restore"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
        )
        self.assert_usage_refusal(result)

    def test_unreadable_document_is_an_input_refusal(self):
        result = run_cli(self.directory, "--json-arg", str(Path(self.directory) / "absent.json"))
        self.assert_usage_refusal(result)
        self.assertEqual(json.loads(result.stderr)["code"], "input_error")

    def test_duplicate_json_members_are_refused(self):
        path = Path(self.directory) / "duplicate.json"
        path.write_text('{"workflow_id":"a","workflow_id":"b"}')
        self.assert_usage_refusal(run_cli(self.directory, "--json-arg", str(path)))

    def test_non_object_document_is_refused(self):
        path = Path(self.directory) / "array.json"
        path.write_text("[]")
        self.assert_usage_refusal(run_cli(self.directory, "--json-arg", str(path)))

    def test_invalid_utf8_document_is_refused(self):
        path = Path(self.directory) / "bytes.json"
        path.write_bytes(b'{"workflow_id":"\xff"}')
        self.assert_usage_refusal(run_cli(self.directory, "--json-arg", str(path)))

    def test_oversized_document_is_refused_without_reading_past_the_cap(self):
        self.assertEqual(wv.DEFAULT_MAX_DOCUMENT_BYTES, 1 << 20)
        path = Path(self.directory) / "large.json"
        path.write_bytes(b"{" + b" " * (wv.DEFAULT_MAX_DOCUMENT_BYTES + 1))
        self.assert_usage_refusal(run_cli(self.directory, "--json-arg", str(path)))

    def test_non_finite_constant_is_refused(self):
        path = Path(self.directory) / "nan.json"
        path.write_text('{"workflow_id": NaN}')
        self.assert_usage_refusal(run_cli(self.directory, "--json-arg", str(path)))

    def test_exit_codes_are_the_published_three(self):
        self.assertEqual(
            (wv.EXIT_OK, wv.EXIT_USAGE, wv.EXIT_INVALID), (0, 2, 3)
        )
        valid = write_document(self.directory, "valid", base_graph())
        invalid = write_document(self.directory, "invalid", crafted_cycle())
        self.assertEqual(run_cli(self.directory, "--json-arg", str(valid)).returncode, 0)
        self.assertEqual(run_cli(self.directory, "--json-arg", str(invalid)).returncode, 3)
        self.assertEqual(run_cli(self.directory).returncode, 2)

    def test_an_unexpected_validation_failure_is_a_closed_internal_refusal(self):
        # `KeyError` is the accepted control: it was already in the handler.
        # `RuntimeError` is the regression: it used to escape as a traceback,
        # status 1, and no verdict at all.
        path = write_document(self.directory, "injected", base_graph())
        for exception in ("RuntimeError", "KeyError"):
            with self.subTest(exception=exception):
                result = run_cli_with_injected_failure(exception, path)
                self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
                self.assertEqual(result.stdout, "")
                self.assertEqual(result.stderr.count("\n"), 1)
                self.assertNotIn("Traceback", result.stdout + result.stderr)
                record = json.loads(result.stderr)
                self.assertEqual(
                    sorted(record),
                    ["code", "next_command", "reason", "retry_after", "verdict"],
                )
                self.assertEqual(record["verdict"], "refuse")
                self.assertEqual(record["code"], "internal_error")
                self.assertTrue(record["reason"])
                self.assertIsNone(record["retry_after"])
                self.assertIsNone(record["next_command"])

    def test_no_refusal_path_writes_a_traceback_or_exits_zero(self):
        cases = [
            (),
            ("--json-arg", str(Path(self.directory) / "absent.json")),
        ]
        for flags in cases:
            with self.subTest(flags=flags):
                result = run_cli(self.directory, *flags)
                self.assertNotEqual(result.returncode, 0)
                self.assertNotIn("Traceback", result.stderr + result.stdout)

    def test_legacy_and_v02_dispatch_is_unchanged(self):
        parser_commands = mvctl.build_parser()._actions
        self.assertTrue(parser_commands)
        result = subprocess.run(
            [sys.executable, "-m", "metaviewer_agents.mvctl", "observe"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 2)
        self.assertIn("invalid command line", result.stderr)


class ReplyContractTests(unittest.TestCase):
    """The emitted records validate against the published run-surface envelope."""

    def setUp(self):
        self.envelope = json.loads(
            (SCHEMA_DIR / "vp.workflow_run.v1.schema.json").read_text()
        )
        self.validator = wv.SchemaValidator(self.envelope)

    def problems(self, instance, reference):
        return [
            error.as_json()
            for error in self.validator._branch(instance, {"$ref": reference}, "")
        ]

    def test_a_success_reply_carries_a_published_revision(self):
        errors, digest = wv.validate_document(base_graph())
        revision = {"workflow_id": base_graph()["workflow_id"], "revision_sha256": digest}
        reply = wv.reply_valid(revision)
        self.assertEqual(self.problems(reply["result"], "#/$defs/Revision"), [])
        self.assertEqual(self.problems(reply, "#/$defs/Reply"), [])
        described = self.envelope["$defs"]["Reply"]["properties"]["op"]["description"]
        self.assertIn("workflow_validate", described)

    def test_a_refusal_reply_carries_a_published_refusal(self):
        reply = wv.reply_refused("document refused: 1 defect(s); first: /nodes/1 [oneOf]")
        self.assertEqual(self.problems(reply["error"], "#/$defs/Refusal"), [])
        self.assertEqual(self.problems(reply, "#/$defs/Reply"), [])
        codes = self.envelope["$defs"]["Refusal"]["properties"]["code"]["enum"]
        self.assertIn(reply["error"]["code"], codes)

    def test_refusal_field_types_survive_a_json_round_trip(self):
        reply = json.loads(json.dumps(wv.reply_refused("document refused: x")))
        self.assertIsNone(reply["result"])
        self.assertIsNone(reply["error"]["retry_after"])
        self.assertIsNone(reply["error"]["next_command"])
        self.assertIsInstance(reply["error"]["reason"], str)


class SchemaCoverageTests(unittest.TestCase):
    def test_every_vendored_file_matches_its_manifest_digest(self):
        manifest = json.loads((SCHEMA_DIR / "MANIFEST.json").read_text())
        self.assertEqual(manifest["schema"], "viewpoint.sdk.schema-manifest/v1")
        recorded = {entry["name"]: entry for entry in manifest["files"]}
        self.assertEqual(len(recorded), 10)
        on_disk = {
            path.name
            for path in SCHEMA_DIR.iterdir()
            if path.name.endswith((".schema.json", ".examples.json"))
        }
        self.assertEqual(on_disk, set(recorded))
        for name, entry in recorded.items():
            with self.subTest(file=name):
                data = (SCHEMA_DIR / name).read_bytes()
                self.assertEqual(hashlib.sha256(data).hexdigest(), entry["sha256"])
                self.assertEqual(len(data), entry["bytes"])
        # The upstream word for absent stays in the copies as data about the
        # source corpus; tracked prose states the English form and the owner who
        # has to change the source before a re-vendor can move the pins.
        self.assertIn("ABSENT \u2014 do not invent", manifest["note"])
        self.assertIn("Byte-identical", manifest["note"])
        self.assertIn("re-vendor", manifest["note"])
        self.assertIn("12 occurrences", manifest["note"])

    def test_the_upstream_marker_occurs_only_in_the_pinned_copies(self):
        # Measured on the vendored bytes: the marker is upstream data, so the
        # count is pinned. Project prose uses the English phrase instead.
        manifest = json.loads((SCHEMA_DIR / "MANIFEST.json").read_text())
        marker = "AUSENTE"
        occurrences = sum(
            (SCHEMA_DIR / entry["name"]).read_text().count(marker)
            for entry in manifest["files"]
        )
        self.assertEqual(occurrences, 12)
        for path in sorted((ROOT / "metaviewer_agents").rglob("*")):
            if not path.is_file() or path.parent == SCHEMA_DIR:
                continue
            if path.suffix not in (".py", ".json", ".md"):
                continue
            with self.subTest(file=str(path.relative_to(ROOT))):
                self.assertNotIn(marker, path.read_text())

    def test_published_schemas_use_only_the_implemented_keywords(self):
        for path in sorted(SCHEMA_DIR.glob("*.schema.json")):
            with self.subTest(schema=path.name):
                schema = json.loads(path.read_text())
                unknown = unsupported_keywords(schema)
                self.assertEqual(unknown, [], f"{path.name} uses {unknown}")
                self.assertTrue(collect_keywords(schema))

    def test_the_keyword_sweep_sees_assertions_nested_inside_if(self):
        # `if` is an assertion with its own subschema. If the sweep stopped at
        # the keyword, a re-vendored schema could start asserting something this
        # validator ignores and the coverage test would stay green.
        schema = {"if": {"exclusiveMaximum": 3}, "then": {"minimum": 0}}
        self.assertEqual(
            collect_keywords(schema),
            {"if", "exclusiveMaximum", "then", "minimum"},
        )
        self.assertEqual(unsupported_keywords(schema), ["exclusiveMaximum"])
        # Control: the same shape built from implemented assertions is clean.
        control = {"if": {"maximum": 3}, "then": {"minimum": 0}}
        self.assertEqual(unsupported_keywords(control), [])

    def test_the_keyword_sweep_records_a_dependency_map(self):
        # `dependentSchemas` asserts that one present member requires another;
        # this validator does not implement it, and walking its children alone
        # kept the coverage check green while the assertion was ignored.
        schema = {"type": "object", "dependentSchemas": {"a": {"required": ["b"]}}}
        self.assertEqual(collect_keywords(schema), {"type", "dependentSchemas", "required"})
        self.assertEqual(unsupported_keywords(schema), ["dependentSchemas"])
        # Control: the same dependency written with an implemented keyword is
        # covered, and its child is still traversed.
        control = {"type": "object", "properties": {"a": {"required": ["b"]}}}
        self.assertEqual(collect_keywords(control), {"type", "required"})
        self.assertEqual(unsupported_keywords(control), [])

    def test_the_missing_trigger_is_the_contains_diagnostic(self):
        # The zero-trigger half of the exactly-one-trigger rule: the accepted
        # fixture minus its trigger node yields one schema diagnostic, while
        # `crafted_two_triggers` covers the `maxContains` half.
        graph = base_graph()
        graph["nodes"] = [item for item in graph["nodes"] if item["kind"] != "trigger"]
        self.assertEqual(len(graph["nodes"]), len(base_graph()["nodes"]) - 1)
        errors = wv.SchemaValidator(wv.load_schema()).errors(graph)
        self.assertEqual(
            [error.as_json() for error in errors],
            [{
                "path": "/nodes",
                "keyword": "contains",
                "detail": "0 matching item(s), at least 1 required",
            }],
        )

    def test_every_local_reference_resolves(self):
        for path in sorted(SCHEMA_DIR.glob("*.schema.json")):
            schema = json.loads(path.read_text())
            validator = wv.SchemaValidator(schema)
            for reference in collect_refs(schema):
                with self.subTest(schema=path.name, reference=reference):
                    self.assertIsInstance(validator._resolve(reference), dict)

    def test_root_level_published_examples_match_their_expectation(self):
        for name, skip in ROOT_PAIRS:
            schema = json.loads((SCHEMA_DIR / f"{name}.schema.json").read_text())
            validator = wv.SchemaValidator(schema)
            for case in json.loads((SCHEMA_DIR / f"{name}.examples.json").read_text())["cases"]:
                if case["case"] in skip:
                    continue
                with self.subTest(pair=name, case=case["case"]):
                    errors = validator.errors(case["instance"])
                    if case["expect"] == "valid":
                        self.assertEqual([error.as_json() for error in errors], [])
                        continue
                    self.assertTrue(errors)
                    # The published fixtures name the defect they contain. A
                    # pointer for the whole document is written "/" there and ""
                    # by RFC 6901, so the comparison normalizes the root only.
                    located = [
                        (error.path or "/", error.keyword) for error in errors
                    ]
                    self.assertIn(
                        (case["expected_path"], case["expected_keyword"]), located
                    )


def unsupported_keywords(schema):
    """Assertions a schema uses that the validator does not implement."""
    return [
        keyword
        for keyword in sorted(collect_keywords(schema))
        if keyword not in wv.SUPPORTED_KEYWORDS
        and keyword not in wv.ANNOTATION_KEYWORDS
    ]


def collect_keywords(schema):
    """Every schema keyword in use, excluding member names and definitions."""
    found = set()

    def walk(current):
        if isinstance(current, dict):
            for key, value in current.items():
                if key in ("properties", "$defs", "definitions", "dependentSchemas"):
                    if key == "dependentSchemas":
                        # The map is an assertion in its own right: record it
                        # before the traversal, or a schema that depends on it
                        # passes the coverage check while being unimplemented.
                        found.add(key)
                    for subschema in value.values():
                        walk(subschema)
                elif key in ("items", "contains", "then", "else", "if", "not",
                             "propertyNames", "additionalProperties"):
                    found.add(key)
                    walk(value)
                elif key in ("allOf", "anyOf", "oneOf", "prefixItems"):
                    found.add(key)
                    for subschema in value:
                        walk(subschema)
                else:
                    found.add(key)
        elif isinstance(current, list):
            for item in current:
                walk(item)

    walk(schema)
    return found


def collect_refs(schema):
    refs = []

    def walk(current):
        if isinstance(current, dict):
            for key, value in current.items():
                if key == "$ref" and isinstance(value, str):
                    refs.append(value)
                elif key in ("properties", "$defs", "definitions"):
                    for subschema in value.values():
                        walk(subschema)
                else:
                    walk(value)
        elif isinstance(current, list):
            for item in current:
                walk(item)

    walk(schema)
    return refs


class McpSurfaceTests(unittest.TestCase):
    def setUp(self):
        self.asyncio = asyncio
        self.server = sdk_mcp_server.create_server()
        self.directory = tempfile.mkdtemp(prefix="wfv-mcp-")

    def request(self, method, params=None, ident=1):
        message = {"jsonrpc": "2.0", "id": ident, "method": method}
        if params is not None:
            message["params"] = params
        return self.asyncio.run(self.server.handle(message))

    def initialize(self):
        return self.request(
            "initialize",
            {
                "protocolVersion": sdk_mcp_server.PROTOCOL_VERSION,
                "capabilities": {},
                "clientInfo": {"name": "tests", "version": "1"},
            },
        )

    def call(self, arguments):
        self.initialize()
        return self.request(
            "tools/call", {"name": "workflow_validate", "arguments": arguments}
        )

    def test_tool_list_publishes_the_operation_name(self):
        self.initialize()
        listed = self.request("tools/list", {})["result"]["tools"]
        self.assertEqual([tool["name"] for tool in listed], ["workflow_validate"])
        self.assertEqual(listed[0]["inputSchema"]["required"], ["json_arg"])
        self.assertEqual(
            sorted(listed[0]["inputSchema"]["properties"]), ["json_arg"]
        )

    def test_valid_document_returns_the_revision_reply(self):
        path = write_document(self.directory, "valid", base_graph())
        result = self.call({"json_arg": str(path)})["result"]
        self.assertFalse(result["isError"])
        payload = result["structuredContent"]
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["op"], "workflow_validate")
        self.assertRegex(payload["result"]["revision_sha256"], r"\A[a-f0-9]{64}\Z")

    def test_refused_document_keeps_the_typed_refusal(self):
        path = write_document(self.directory, "cycle", crafted_cycle())
        result = self.call({"json_arg": str(path)})["result"]
        self.assertTrue(result["isError"])
        payload = result["structuredContent"]
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["error"]["code"], "INVALID_GRAPH")
        self.assertIsNone(payload["error"]["retry_after"])
        self.assertIsNone(payload["error"]["next_command"])
        self.assertIn("cycle", payload["error"]["reason"] + json.dumps(payload))

    def assert_transport_error(self, reply, reason=REASON_ARGUMENTS):
        self.assertEqual(sorted(reply), ["error", "id", "jsonrpc"])
        assert_recovery_fields(self, reply["error"], -32602, "Invalid params", reason)

    def test_closed_arguments_are_transport_errors(self):
        for arguments in ({}, {"json_arg": ""}, {"json_arg": 1}, {"other": "x"}):
            with self.subTest(arguments=arguments):
                # A caller mistake is answered at the transport level: the
                # published Refusal enum has no caller code, so publishing one
                # would assert a verdict about a document that was never read.
                self.assert_transport_error(self.call(arguments))

    def test_unknown_tool_is_a_transport_error(self):
        self.initialize()
        self.assert_transport_error(
            self.request(
                "tools/call", {"name": "workflow_run", "arguments": {"json_arg": "x"}}
            ),
            REASON_TOOL,
        )

    def test_unreadable_document_is_a_transport_error(self):
        self.assert_transport_error(
            self.call({"json_arg": str(Path(self.directory) / "absent.json")}),
            REASON_DOCUMENT,
        )

    def test_surrogate_and_non_ascii_documents_are_closed_at_the_boundary(self):
        graph = base_graph()
        node(graph, "plan")["instruction"] = "\ud800"
        surrogate = Path(self.directory) / "surrogate.json"
        surrogate.write_text(json.dumps(graph))
        # An unpaired surrogate is never canonicalized: the transport reports the
        # call's own defect instead of an internal failure.
        self.assert_transport_error(
            self.call({"json_arg": str(surrogate)}), REASON_DOCUMENT
        )

        shaped = base_graph()
        shaped["inputs"]["\u00b2"] = "text"
        superscript = write_document(self.directory, "superscript", shaped)
        refused = self.call({"json_arg": str(superscript)})["result"]
        self.assertTrue(refused["isError"])
        published = refused["structuredContent"]["error"]
        self.assertEqual(published["code"], "INVALID_GRAPH")
        self.assertIn("[pattern]", published["reason"])
        self.assertIsNone(published["retry_after"])
        self.assertIsNone(published["next_command"])

    def test_uninitialized_tools_list_is_refused(self):
        self.assertEqual(self.request("tools/list", {})["error"]["code"], -32000)


class JoinRuleTests(unittest.TestCase):
    """The join rule reads every mandatory input, control and data alike."""

    def test_the_incompatible_graph_is_refused_as_a_join(self):
        graph = crafted_incompatible_outcomes()
        errors, digest = wv.validate_document(graph)
        self.assertIsNone(digest)
        self.assertEqual({error.keyword for error in errors}, {"impossible-join"})
        ask = [node["id"] for node in graph["nodes"]].index("ask")
        self.assertIn("/nodes/" + str(ask), [error.path for error in errors])
        self.assertIn("build.passed both true and false", errors[0].detail)

    def test_the_compatible_graph_is_accepted(self):
        errors, digest = wv.validate_document(crafted_compatible_outcomes())
        self.assertEqual(errors, [])
        self.assertRegex(digest, r"\A[a-f0-9]{64}\Z")
        # The only difference from the refused graph is the one rewired edge.
        self.assertNotEqual(
            json.dumps(crafted_compatible_outcomes()), json.dumps(crafted_incompatible_outcomes())
        )

    def test_every_activation_of_the_contradiction_is_reported(self):
        graph = crafted_incompatible_outcomes()
        errors = wv.validate_document(graph)[0]
        ids = [node["id"] for node in graph["nodes"]]
        reported = {ids[int(error.path.split("/")[2])] for error in errors}
        # The approval cannot be activated and neither can any step that needs
        # its answer, so each of those activations is reported, not just the first.
        self.assertEqual(reported, {"ask", "snap", "edit", "out"})


class CheckpointRuleTests(unittest.TestCase):
    """Both checkpoint rules bind a checkpoint no edit consumes."""

    def test_an_unconsumed_checkpoint_start_is_refused_alone(self):
        errors, digest = wv.validate_document(crafted_unconsumed_checkpoint_start())
        self.assertIsNone(digest)
        self.assertEqual([error.keyword for error in errors], ["checkpoint-start"])

    def test_an_unconsumed_checkpoint_slot_is_refused_alone(self):
        errors, digest = wv.validate_document(crafted_unconsumed_checkpoint_slot())
        self.assertIsNone(digest)
        self.assertEqual([error.keyword for error in errors], ["checkpoint-slot"])

    def test_the_consumed_checkpoint_of_the_published_graph_is_accepted(self):
        self.assertEqual(wv.validate_document(base_graph())[0], [])


class ApprovalCardinalityTests(unittest.TestCase):
    """Exactly one edit per approval, checked from both sides."""

    def test_an_approval_with_two_edits_is_refused(self):
        errors = wv.validate_document(crafted_second_edit())[0]
        self.assertEqual([error.keyword for error in errors], ["approval-correlation"])
        self.assertIn("authorizes 2 edits", errors[0].detail)

    def test_an_approval_without_an_edit_is_refused(self):
        errors = wv.validate_document(crafted_approval_correlation())[0]
        self.assertEqual([error.keyword for error in errors], ["approval-correlation"])
        self.assertIn("authorizes no edit", errors[0].detail)


class EditSlotCorrelationTests(unittest.TestCase):
    """Approval, checkpoint and edit of one edit must share one slot source."""

    def test_a_second_reachable_slot_open_is_accepted(self):
        # The control for the refusal below: a second borrow alone is legal, so
        # the refusal is attributable to the rewired port and nothing else.
        errors, digest = wv.validate_document(crafted_two_slots())
        self.assertEqual(errors, [])
        self.assertRegex(digest, r"\A[a-f0-9]{64}\Z")
        self.assertNotEqual(
            json.dumps(crafted_two_slots()), json.dumps(base_graph())
        )

    def test_rewiring_only_the_edit_slot_is_the_shared_slot_refusal(self):
        errors, digest = wv.validate_document(crafted_edit_slot_rewire())
        self.assertIsNone(digest)
        # The only difference from the accepted control is `edit.slot`'s
        # provider, and the only diagnostic is the shared-slot comparison:
        # `desk2.slot` is a real borrow, so `slot-source` stays quiet, and
        # `snap.slot` still matches `ask.slot`, so `checkpoint-slot` stays quiet.
        self.assertEqual([error.keyword for error in errors], ["approval-correlation"])
        self.assertIn("do not share one slot source", errors[0].detail)
        self.assertIn("edit", errors[0].detail)


class DefaultReferenceTests(unittest.TestCase):
    """`defaults.*` has to name a declared input of the matching type."""

    def test_an_undeclared_default_reference_is_refused(self):
        errors, digest = wv.validate_document(crafted_default_agent_absent())
        self.assertIsNone(digest)
        self.assertEqual([error.keyword for error in errors], ["input-ref"])
        self.assertEqual(errors[0].path, "/defaults/agent_id")
        self.assertIn("'ghost'", errors[0].detail)
        self.assertIn("not a declared agent_id input", errors[0].detail)

    def test_a_default_reference_of_the_wrong_type_is_refused(self):
        errors, digest = wv.validate_document(crafted_default_profile_type())
        self.assertIsNone(digest)
        self.assertEqual([error.keyword for error in errors], ["input-ref"])
        self.assertEqual(errors[0].path, "/defaults/profile_id")
        self.assertIn("'agent'", errors[0].detail)
        self.assertIn("not a declared profile_id input", errors[0].detail)

    def test_the_published_defaults_are_accepted(self):
        self.assertEqual(wv.validate_document(base_graph())[0], [])
        self.assertEqual(
            sorted(base_graph()["defaults"]), ["agent_id", "profile_id"]
        )


class DeepGraphTests(unittest.TestCase):
    """A long graph's verdict does not depend on the recursion limit."""

    def test_a_deep_acyclic_graph_is_accepted(self):
        graph = deep_chain()
        self.assertGreater(len(json.dumps(graph)), 100000)
        errors, digest = wv.validate_document(graph)
        self.assertEqual(errors, [])
        self.assertRegex(digest, r"\A[a-f0-9]{64}\Z")

    def test_a_deep_acyclic_graph_is_accepted_by_the_cli(self):
        directory = tempfile.mkdtemp(prefix="wfv-deep-")
        path = write_document(directory, "deep", deep_chain())
        result = run_cli(directory, "--json-arg", str(path))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stderr, "")
        self.assertEqual(result.stdout.count("\n"), 1)

    def test_a_cycle_at_depth_is_refused_by_the_cli(self):
        directory = tempfile.mkdtemp(prefix="wfv-deep-cycle-")
        path = write_document(directory, "deep-cycle", deep_cycle())
        result = run_cli(directory, "--json-arg", str(path))
        self.assertEqual(result.returncode, 3, result.stdout + result.stderr)
        self.assertEqual(result.stderr, "")
        reply = json.loads(result.stdout)
        self.assertIn("[cycle]", reply["error"]["reason"])


class InputStrictnessTests(unittest.TestCase):
    """Non-ASCII member names and unpaired surrogates stay closed refusals."""

    def setUp(self):
        self.directory = self.enterContext(tempfile.TemporaryDirectory(prefix="wfv-input-"))

    def test_an_unpaired_surrogate_is_an_input_refusal(self):
        graph = base_graph()
        node(graph, "plan")["instruction"] = "\ud800"
        path = Path(self.directory) / "surrogate.json"
        path.write_text(json.dumps(graph))
        self.assertIn("\\ud800", path.read_text())
        result = run_cli(self.directory, "--json-arg", str(path))
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertEqual(result.stdout, "")
        record = json.loads(result.stderr)
        self.assertEqual(record["code"], "input_error")
        self.assertNotIn("Traceback", result.stderr)

    def test_a_paired_surrogate_and_non_bmp_text_are_accepted(self):
        graph = base_graph()
        node(graph, "plan")["instruction"] = "caf\u00e9 \u2615 \U0001f600"
        errors, digest = wv.validate_document(graph)
        self.assertEqual(errors, [])
        self.assertRegex(digest, r"\A[a-f0-9]{64}\Z")
        path = write_document(self.directory, "astral", graph)
        result = run_cli(self.directory, "--json-arg", str(path))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_a_non_ascii_member_name_is_a_pattern_defect_not_a_crash(self):
        graph = base_graph()
        graph["inputs"]["\u00b2"] = "text"
        errors, digest = wv.validate_document(graph)
        self.assertIsNone(digest)
        self.assertEqual([(error.path, error.keyword) for error in errors],
                         [("/inputs", "pattern")])
        path = write_document(self.directory, "superscript", graph)
        result = run_cli(self.directory, "--json-arg", str(path))
        self.assertEqual(result.returncode, 3, result.stdout + result.stderr)
        self.assertEqual(result.stderr, "")

    def test_a_rejected_inputs_key_is_not_echoed(self):
        graph = base_graph()
        marker = "private-" + "x" * 56
        for value, defects in (
            ("text", "1 defect(s); first: /inputs [pattern]"),
            ("unknown", "2 defect(s); first: /inputs [enum]; /inputs [pattern]"),
        ):
            with self.subTest(value=value):
                graph["inputs"][marker + " "] = value
                path = write_document(self.directory, "rejected-key", graph)
                result = run_cli(self.directory, "--json-arg", str(path))
                self.assertEqual(result.returncode, wv.EXIT_INVALID, result.stderr)
                self.assertEqual(result.stderr, "")
                reply = json.loads(result.stdout)
                self.assertFalse(reply["ok"])
                self.assertEqual(reply["error"], {
                    "code": "INVALID_GRAPH",
                    "reason": f"document refused: {defects}",
                    "retry_after": None,
                    "next_command": None,
                })
                self.assertNotIn(marker, result.stdout)


class InputPathTests(unittest.TestCase):
    """A path the platform cannot open is the caller's defect, not ours."""

    def test_a_nul_in_the_path_is_an_input_defect(self):
        with self.assertRaises(wv.InputError):
            wv.read_document("a\x00b")
        with self.assertRaises(wv.InputError):
            wv.call_mcp_tool({"json_arg": "a\x00b"})

    def test_the_mcp_surface_reports_it_as_invalid_params(self):
        import asyncio

        server = sdk_mcp_server.create_server()
        asyncio.run(server.handle({
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": sdk_mcp_server.PROTOCOL_VERSION,
                "capabilities": {},
                "clientInfo": {"name": "tests", "version": "1"},
            },
        }))
        reply = asyncio.run(server.handle({
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {"name": "workflow_validate", "arguments": {"json_arg": "a\x00b"}},
        }))
        assert_recovery_fields(
            self, reply["error"], -32602, "Invalid params", REASON_DOCUMENT
        )

    def test_an_idle_fifo_is_refused_by_both_entry_points(self):
        directory = self.enterContext(tempfile.TemporaryDirectory(prefix="wfv-fifo-"))
        path = Path(directory) / "idle.fifo"
        os.mkfifo(path)
        # Keep a writer connected without sending data or EOF.
        writer = os.open(path, os.O_RDWR | os.O_NONBLOCK)
        self.addCleanup(os.close, writer)
        with self.subTest(entry_point="CLI"):
            result = run_cli(directory, "--json-arg", str(path), timeout=8)
            self.assertEqual(result.returncode, 2)
            self.assertEqual(result.stdout, "")
            self.assertEqual(json.loads(result.stderr), {
                "code": "input_error",
                "reason": "invalid input file",
                "retry_after": None,
                "next_command": None,
                "verdict": "refuse",
            })
        with self.subTest(entry_point="MCP"):
            result = run_mcp(mcp_frame(mcp_initialize()) + mcp_frame(mcp_validate(path)))
            self.assertEqual(result.returncode, sdk_mcp_server.EXIT_REFUSED)
            self.assertEqual(result.stderr, "")
            initialize, reply = map(json.loads, result.stdout.splitlines())
            self.assertEqual(initialize["result"]["serverInfo"]["name"], sdk_mcp_server.SERVER_NAME)
            assert_recovery_fields(
                self, reply["error"], -32602, "Invalid params", REASON_DOCUMENT
            )


class DepthSafetyTests(unittest.TestCase):
    """The offline reader counts JSON nesting before passing input to the decoder."""

    def setUp(self):
        self.directory = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="wfv-depth-")))

    def test_at_the_depth_cap_both_entry_points_return_invalid_graph(self):
        path = self.directory / "depth-limit.json"
        path.write_text(serialized_deep_edge(64), encoding="utf-8")
        cli = run_cli(self.directory, "--json-arg", str(path), timeout=8)
        self.assertEqual(cli.returncode, wv.EXIT_INVALID, cli.stdout + cli.stderr)
        self.assertEqual(cli.stderr, "")
        reply = json.loads(cli.stdout)
        self.assertFalse(reply["ok"])
        self.assertIsNone(reply["result"])
        self.assertEqual(reply["error"]["code"], "INVALID_GRAPH")
        self.assertIn("/edges/0", reply["error"]["reason"])
        self.assertIsNone(reply["error"]["retry_after"])
        self.assertIsNone(reply["error"]["next_command"])

        mcp = run_mcp(mcp_frame(mcp_initialize()) + mcp_frame(mcp_validate(path)))
        self.assertEqual(mcp.returncode, sdk_mcp_server.EXIT_REFUSED)
        self.assertEqual(mcp.stderr, "")
        initialize, call = map(json.loads, mcp.stdout.splitlines())
        self.assertEqual(initialize["result"]["serverInfo"]["name"], sdk_mcp_server.SERVER_NAME)
        self.assertTrue(call["result"]["isError"])
        self.assertEqual(call["result"]["structuredContent"], reply)

    def test_above_the_depth_cap_both_entry_points_refuse_the_input(self):
        for depth in (65, 1203):
            with self.subTest(depth=depth):
                path = self.directory / "over-depth.json"
                path.write_text(serialized_deep_edge(depth), encoding="utf-8")
                cli = run_cli(self.directory, "--json-arg", str(path), timeout=8)
                mcp = run_mcp(mcp_frame(mcp_initialize()) + mcp_frame(mcp_validate(path)))
                self.assertEqual(mcp.returncode, sdk_mcp_server.EXIT_REFUSED)
                self.assertEqual(mcp.stderr, "")
                initialize, call = map(json.loads, mcp.stdout.splitlines())
                self.assertEqual(initialize["result"]["serverInfo"]["name"], sdk_mcp_server.SERVER_NAME)
                with self.subTest(entry_point="CLI"):
                    self.assertEqual(cli.returncode, wv.EXIT_USAGE, cli.stdout + cli.stderr)
                    self.assertEqual(cli.stdout, "")
                    self.assertEqual(json.loads(cli.stderr), {
                        "code": "input_error",
                        "reason": "invalid input file",
                        "retry_after": None,
                        "next_command": None,
                        "verdict": "refuse",
                    })
                with self.subTest(entry_point="MCP"):
                    assert_recovery_fields(
                        self, call["error"], -32602, "Invalid params", REASON_DOCUMENT
                    )

    def test_brackets_and_escaped_quotes_in_strings_do_not_count_toward_depth(self):
        graph = base_graph()
        node(graph, "plan")["instruction"] = ('[{"' + "\\" + "\\") * 80 + ']}'
        path = write_document(self.directory, "brackets-in-instruction", graph)
        result = run_cli(self.directory, "--json-arg", str(path), timeout=8)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stderr, "")
        self.assertTrue(json.loads(result.stdout)["ok"])

    def test_a_deep_item_alone_does_not_change_a_valid_document(self):
        # Control: the same graph with the edge restored stays accepted, so the
        # depth handling above is about the refused item and nothing else.
        errors, digest = wv.validate_document(base_graph())
        self.assertEqual(errors, [])
        self.assertRegex(digest, r"\A[a-f0-9]{64}\Z")


class ClosedReaderTests(unittest.TestCase):
    """A caller that closes the reader gets a status, never raw diagnostics."""

    def setUp(self):
        self.directory = tempfile.mkdtemp(prefix="wfv-pipe-")

    def assert_quiet(self, result, expected):
        self.assertEqual(result.returncode, expected, result.stderr[-400:])
        self.assertNotIn(b"Traceback", result.stderr)
        self.assertNotIn(b"BrokenPipeError", result.stderr)
        self.assertNotIn(b"Exception ignored", result.stderr)

    def test_the_cli_reports_a_closed_reader_without_a_raw_exception(self):
        for name, document in (("valid", base_graph()), ("cycle", crafted_cycle())):
            with self.subTest(document=name):
                path = write_document(self.directory, name, document)
                result = run_with_closed_reader(
                    [
                        sys.executable,
                        "-B",
                        "-m",
                        "metaviewer_agents.mvctl",
                        "workflow",
                        "validate",
                        "--json-arg",
                        str(path),
                    ]
                )
                # The record never reached the caller, so no verdict was
                # produced, and the caller always learns why: one closed
                # refusal, all five fields, no raw exception.
                self.assert_quiet(result, wv.EXIT_USAGE)
                assert_closed_record(
                    self, result.stderr, "internal_error", UNDELIVERABLE_REASON
                )

    def test_the_launcher_reports_a_closed_reader_without_a_raw_exception(self):
        path = write_document(self.directory, "cycle", crafted_cycle())
        payload = (mcp_frame(mcp_initialize()) + mcp_frame(mcp_validate(path))).encode("utf-8")
        result = run_with_closed_reader(
            [sys.executable, "-B", "-m", "metaviewer_agents.sdk_mcp_server"], payload
        )
        self.assert_quiet(result, sdk_mcp_server.EXIT_WRITE_FAILED)
        self.assertEqual(result.stderr, b"")

    def test_the_launcher_reports_a_closed_reader_of_a_workflow_reply(self):
        path = write_document(self.directory, "cycle-after-initialize", crafted_cycle())
        with subprocess.Popen(
            [sys.executable, "-B", "-m", "metaviewer_agents.sdk_mcp_server"],
            cwd=str(ROOT),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        ) as process:
            try:
                process.stdin.write(mcp_frame(mcp_initialize()))
                process.stdin.flush()
                self.assertTrue(select.select([process.stdout], [], [], 8)[0])
                initialized = json.loads(process.stdout.readline())
                self.assertEqual(initialized["id"], 1)
                self.assertEqual(initialized["result"]["serverInfo"]["name"], sdk_mcp_server.SERVER_NAME)
                process.stdout.close()
                process.stdin.write(mcp_frame(mcp_validate(path)))
                process.stdin.close()
                self.assertEqual(process.wait(timeout=8), sdk_mcp_server.EXIT_WRITE_FAILED)
                self.assertEqual(process.stderr.read(), "")
            finally:
                if process.poll() is None:
                    process.kill()

    def test_help_reports_a_closed_reader_without_a_raw_exception(self):
        argv = [sys.executable, "-B", "-m", "metaviewer_agents.mvctl", "workflow", "validate", "--help"]
        open_reader = subprocess.run(argv, cwd=ROOT, capture_output=True, timeout=8)
        self.assertEqual(open_reader.returncode, 0)
        self.assertIn(b"usage: mvctl workflow validate", open_reader.stdout)
        self.assertEqual(open_reader.stderr, b"")

        closed_reader = run_with_closed_reader(argv)
        self.assert_quiet(closed_reader, wv.EXIT_USAGE)
        assert_closed_record(
            self, closed_reader.stderr.decode(), "internal_error", UNDELIVERABLE_REASON
        )

    def test_an_open_reader_keeps_the_published_codes(self):
        # Control: the same two commands over an open pipe keep 3 and 0.
        path = write_document(self.directory, "cycle-control", crafted_cycle())
        refused = run_cli(self.directory, "--json-arg", str(path))
        self.assertEqual(refused.returncode, wv.EXIT_INVALID)
        self.assertEqual(json.loads(refused.stdout)["error"]["code"], "INVALID_GRAPH")
        valid = write_document(self.directory, "valid-control", base_graph())
        self.assertEqual(run_cli(self.directory, "--json-arg", str(valid)).returncode, 0)


class ClosedDescriptorTests(unittest.TestCase):
    """A descriptor closed before startup is reported, never raised.

    The shell closes the descriptor before the interpreter starts, which is how
    a caller passes a closed stream to `exec`; the interpreter then holds no
    stream object for it, so both entry points have to check before using one.
    """

    def setUp(self):
        self.directory = tempfile.mkdtemp(prefix="wfv-fd-")

    def assert_quiet(self, result):
        self.assertNotIn("Traceback", result.stderr)
        self.assertNotIn("AttributeError", result.stderr)
        self.assertNotIn("Exception ignored", result.stderr)

    def test_the_launcher_reports_a_closed_input_descriptor(self):
        result = run_with_closed_descriptor(
            [sys.executable, "-B", "-m", "metaviewer_agents.sdk_mcp_server"], 0
        )
        self.assert_quiet(result)
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "")
        self.assertEqual(result.stderr, "")

    def test_the_launcher_reports_a_closed_output_descriptor(self):
        result = run_with_closed_descriptor(
            [sys.executable, "-B", "-m", "metaviewer_agents.sdk_mcp_server"],
            1,
            payload=mcp_frame(mcp_initialize()),
        )
        self.assert_quiet(result)
        self.assertEqual(result.returncode, sdk_mcp_server.EXIT_WRITE_FAILED)
        self.assertEqual(result.stderr, "")

    def test_the_cli_reports_a_closed_output_descriptor(self):
        for name, document in (("valid", base_graph()), ("cycle", crafted_cycle())):
            with self.subTest(document=name):
                path = write_document(self.directory, name, document)
                result = run_with_closed_descriptor(
                    [
                        sys.executable,
                        "-B",
                        "-m",
                        "metaviewer_agents.mvctl",
                        "workflow",
                        "validate",
                        "--json-arg",
                        str(path),
                    ],
                    1,
                )
                # No verdict reached the caller, so the documented status is 2
                # and the record on stderr says why the verdict is missing.
                self.assert_quiet(result)
                self.assertEqual(result.returncode, wv.EXIT_USAGE)
                self.assertEqual(result.stdout, "")
                assert_closed_record(
                    self, result.stderr, "internal_error", UNDELIVERABLE_REASON
                )

    def test_open_descriptors_keep_the_published_codes(self):
        # Control: the same documents and argv with both descriptors open.
        valid = write_document(self.directory, "open-valid", base_graph())
        accepted = run_cli(self.directory, "--json-arg", str(valid))
        self.assertEqual(accepted.returncode, 0)
        self.assertEqual(accepted.stderr, "")
        refused = write_document(self.directory, "open-cycle", crafted_cycle())
        self.assertEqual(run_cli(self.directory, "--json-arg", str(refused)).returncode, 3)


class OrderingTests(unittest.TestCase):
    """Diagnostics do not depend on the process hash seed or on digit names."""

    DIAGNOSTICS = (
        "import json,sys;"
        "sys.path.insert(0,sys.argv[1]);"
        "from metaviewer_agents import workflow_validate as wv;"
        "doc=json.load(open(sys.argv[2]));"
        "print(json.dumps([e.as_json() for e in wv.validate_document(doc)[0]]))"
    )

    def test_a_digit_only_member_name_is_a_name_and_orders_as_text(self):
        graph = base_graph()
        name = "1" * 5000
        graph["inputs"][name] = "bogus"
        errors, digest = wv.validate_document(graph)
        self.assertIsNone(digest)
        self.assertIn("/inputs/" + name, [error.path for error in errors])
        ordered = sorted(errors, key=wv._sort_key)
        self.assertEqual([error.path for error in ordered],
                         [error.path for error in errors])
        directory = tempfile.mkdtemp(prefix="wfv-digits-")
        path = write_document(directory, "digits", graph)
        result = run_cli(directory, "--json-arg", str(path))
        self.assertEqual(result.returncode, wv.EXIT_INVALID, result.stdout + result.stderr)
        self.assertEqual(json.loads(result.stdout)["error"]["code"], "INVALID_GRAPH")

    def test_short_digit_only_member_names_order_lexically(self):
        graph = base_graph()
        graph["inputs"].update({"2": "bogus", "10": "bogus"})
        errors, digest = wv.validate_document(graph)
        self.assertIsNone(digest)
        self.assertEqual([(error.path, error.keyword) for error in errors],
                         [("/inputs/10", "enum"), ("/inputs/2", "enum")])

    def test_the_full_diagnostics_are_identical_across_hash_seeds(self):
        directory = tempfile.mkdtemp(prefix="wfv-seed-")
        graphs = {
            "incompatible": crafted_incompatible_outcomes(),
            "competing": crafted_competing_contradictions(),
            "cycle": crafted_cycle(),
            "disconnected": crafted_disconnected_cycle(),
            "valid": base_graph(),
        }
        for name, graph in graphs.items():
            path = write_document(directory, name, graph)
            outputs = set()
            for seed in ("0", "1", "2", "4294967295"):
                result = subprocess.run(
                    [sys.executable, "-B", "-c", self.DIAGNOSTICS, str(ROOT), str(path)],
                    cwd=str(ROOT),
                    env=dict(os.environ, PYTHONHASHSEED=seed),
                    capture_output=True,
                    text=True,
                    timeout=120,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                outputs.add(result.stdout)
            with self.subTest(graph=name):
                self.assertEqual(len(outputs), 1, outputs)
                if name == "competing":
                    errors = json.loads(next(iter(outputs)))
                    self.assertEqual(len(errors), 1, errors)
                    self.assertEqual(errors[0]["keyword"], "impossible-join")
                    self.assertIn("bbuild.passed both true and false", errors[0]["detail"])


class DisconnectedCycleTests(unittest.TestCase):
    """A cycle the trigger never reaches is still a cycle."""

    def test_a_disconnected_cycle_is_reported_with_the_unreachable_nodes(self):
        errors, digest = wv.validate_document(crafted_disconnected_cycle())
        self.assertIsNone(digest)
        codes = [error.keyword for error in errors]
        self.assertIn("cycle", codes)
        self.assertEqual(codes.count("unreachable"), 2)
        cycle = [error for error in errors if error.keyword == "cycle"]
        self.assertEqual(len(cycle), 1)
        self.assertIn("loop1", cycle[0].detail)

    def test_a_reachable_cycle_still_reports_exactly_once(self):
        errors, _ = wv.validate_document(crafted_cycle())
        self.assertEqual([error.keyword for error in errors], ["cycle"])


def independent_digest(document):
    """The pinned rule computed through a different standard-library path."""
    text = json.dumps(document, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(wv.DIGEST_DOMAIN + text.encode("utf-8")).hexdigest()


# Measured outside this module on the vendored fixtures, before the local rule
# was pinned here, so a change of the rule shows up as a changed vector.
DIGEST_VECTORS = {
    "valid/build-test-approve-verified-edit":
        "b50f9ec9c79747da7e9e7f73f49a8b845dbf22211c572e4d1aa3e8c641ebe69a",
    "valid/observe-status-strip":
        "c84f8473e3f6e88a8b257a294d8cb99783dab9ce7b6e76e023dc7213229170ed",
}


class DigestVectorTests(unittest.TestCase):
    """The local digest rule is pinned by vectors derived outside it."""

    def test_the_two_measured_vectors_are_pinned(self):
        seen = set()
        for case in load_cases():
            expected = DIGEST_VECTORS.get(case["case"])
            if expected is None:
                continue
            seen.add(case["case"])
            with self.subTest(case=case["case"]):
                self.assertEqual(wv.canonical_digest(case["instance"]), expected)
                self.assertEqual(independent_digest(case["instance"]), expected)
        self.assertEqual(seen, set(DIGEST_VECTORS))


class LauncherTests(unittest.TestCase):
    """The stdio entry point an MCP client actually starts."""

    def setUp(self):
        self.directory = tempfile.mkdtemp(prefix="wfv-launch-")

    def launch(self, messages):
        return run_mcp("".join(map(mcp_frame, messages)))

    def conversation(self):
        valid = write_document(self.directory, "valid", base_graph())
        refused = write_document(self.directory, "cycle", crafted_cycle())
        return [
            mcp_initialize(),
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
            mcp_validate(valid, ident=3),
            mcp_validate(refused, ident=4),
            {
                "jsonrpc": "2.0",
                "id": 5,
                "method": "tools/call",
                "params": {"name": "workflow_validate", "arguments": {}},
            },
        ]

    def test_initialize_list_call_and_refusal_through_the_launcher(self):
        # The conversation carries a refused document and a refused call, so the
        # session status reports a refusal while every request is still answered.
        result = self.launch(self.conversation())
        self.assertEqual(result.returncode, sdk_mcp_server.EXIT_REFUSED, result.stderr)
        self.assertEqual(result.stderr, "")
        self.assertNotIn("Traceback", result.stdout + result.stderr)
        replies = [json.loads(line) for line in result.stdout.splitlines()]
        self.assertEqual([reply["id"] for reply in replies], [1, 2, 3, 4, 5])

        self.assertEqual(replies[0]["result"]["serverInfo"]["name"], sdk_mcp_server.SERVER_NAME)
        listed = replies[1]["result"]["tools"]
        self.assertEqual([tool["name"] for tool in listed], list(sdk_mcp_server.TOOL_NAMES))

        revision = replies[2]["result"]
        self.assertFalse(revision["isError"])
        self.assertEqual(revision["structuredContent"]["op"], "workflow_validate")
        self.assertRegex(
            revision["structuredContent"]["result"]["revision_sha256"], r"\A[a-f0-9]{64}\Z"
        )

        refusal = replies[3]["result"]
        self.assertTrue(refusal["isError"])
        published = refusal["structuredContent"]["error"]
        self.assertEqual(sorted(published), ["code", "next_command", "reason", "retry_after"])
        self.assertEqual(published["code"], "INVALID_GRAPH")
        self.assertIsNone(published["retry_after"])
        self.assertIsNone(published["next_command"])
        self.assertIn("[cycle]", published["reason"])

        assert_recovery_fields(
            self, replies[4]["error"], -32602, "Invalid params", REASON_ARGUMENTS
        )

    def test_the_launcher_exits_cleanly_on_an_empty_conversation(self):
        result = self.launch([])
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "")
        self.assertEqual(result.stderr, "")

    def test_a_clean_conversation_exits_zero(self):
        # Control for the refusal status: the same entry point, the same frames
        # without any refusal, keeps status 0.
        valid = write_document(self.directory, "clean", base_graph())
        result = self.launch(
            [
                mcp_initialize(),
                {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
                mcp_validate(valid, ident=3),
            ]
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        replies = [json.loads(line) for line in result.stdout.splitlines()]
        self.assertEqual([reply["id"] for reply in replies], [1, 2, 3])
        self.assertFalse(replies[2]["result"]["isError"])

    def test_an_internal_boundary_failure_is_a_closed_error(self):
        # A failure inside validation is reported as one closed `-32603` record
        # with the published recovery fields, and the session status is nonzero.
        path = write_document(self.directory, "injected", base_graph())
        payload = mcp_frame(mcp_initialize()) + mcp_frame(mcp_validate(path, ident=3))
        result = run_launcher_with_injected_failure(payload)
        self.assertEqual(result.returncode, sdk_mcp_server.EXIT_REFUSED, result.stderr)
        self.assertEqual(result.stderr, "")
        self.assertNotIn("Traceback", result.stdout + result.stderr)
        replies = [json.loads(line) for line in result.stdout.splitlines()]
        self.assertEqual([reply["id"] for reply in replies], [1, 3])
        assert_recovery_fields(
            self, replies[1]["error"], -32603, "Internal error",
            "the call failed inside the server without a published refusal",
        )

    def test_an_unexpected_boundary_failure_is_a_closed_error(self):
        # `KeyError` at `call_mcp_tool` is the accepted control; every other
        # combination is the regression: an exception no handler anticipated
        # used to escape as a traceback, status 1, and only the initialization
        # reply. The session stays open and the status still reports the refusal.
        path = write_document(self.directory, "injected", base_graph())
        payload = mcp_frame(mcp_initialize()) + mcp_frame(mcp_validate(path, ident=3))
        for target in ("call_mcp_tool", "validate_document"):
            for exception in ("RuntimeError", "KeyError"):
                with self.subTest(target=target, exception=exception):
                    result = run_launcher_with_injected_failure(payload, exception, target)
                    self.assertEqual(
                        result.returncode, sdk_mcp_server.EXIT_REFUSED, result.stderr
                    )
                    self.assertEqual(result.stderr, "")
                    self.assertNotIn("Traceback", result.stdout + result.stderr)
                    replies = [json.loads(line) for line in result.stdout.splitlines()]
                    self.assertEqual([reply["id"] for reply in replies], [1, 3])
                    assert_recovery_fields(
                        self, replies[1]["error"], -32603, "Internal error",
                        "the call failed inside the server without a published refusal",
                    )

    def test_an_unexpected_request_failure_keeps_the_session_open(self):
        # The guard also sits outside the tool boundary: the request gets the
        # same closed record and the next frame is still served.
        payload = (
            mcp_frame(mcp_initialize())
            + mcp_frame({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
            + mcp_frame({"jsonrpc": "2.0", "id": 3, "method": "ping", "params": {}})
        )
        for exception in ("RuntimeError", "KeyError"):
            with self.subTest(exception=exception):
                result = run_launcher_with_injected_failure(payload, exception, "tools/list")
                self.assertEqual(result.returncode, sdk_mcp_server.EXIT_REFUSED, result.stderr)
                self.assertEqual(result.stderr, "")
                self.assertNotIn("Traceback", result.stdout + result.stderr)
                replies = [json.loads(line) for line in result.stdout.splitlines()]
                self.assertEqual([reply["id"] for reply in replies], [1, 2, 3])
                assert_recovery_fields(
                    self, replies[1]["error"], -32603, "Internal error",
                    "the call failed inside the server without a published refusal",
                )
                self.assertEqual(replies[2], {"jsonrpc": "2.0", "id": 3, "result": {}})

    def test_an_unparsable_frame_is_a_parse_error_not_a_traceback(self):
        # The refusal is recoverable: the next frame is served from the same
        # session, and the status at EOF reports that a refusal was delivered.
        result = run_mcp(
            mcp_frame(mcp_initialize())
            + "{not json}\n"
            + mcp_frame({"jsonrpc": "2.0", "id": 9, "method": "ping", "params": {}})
        )
        self.assertEqual(result.returncode, sdk_mcp_server.EXIT_REFUSED, result.stderr)
        self.assertEqual(result.stderr, "")
        replies = [json.loads(line) for line in result.stdout.splitlines()]
        self.assertEqual(len(replies), 3)
        self.assertEqual(sorted(replies[1]), ["error", "id", "jsonrpc"])
        assert_recovery_fields(self, replies[1]["error"], -32700, "Parse error", REASON_PARSE)
        self.assertEqual(replies[2], {"jsonrpc": "2.0", "id": 9, "result": {}})

    def test_a_terminal_framing_refusal_exits_nonzero(self):
        valid = mcp_frame(mcp_initialize())
        at_cap = valid.rjust(sdk_mcp_server.MAX_FRAME_BYTES)
        for payload in (valid, at_cap):
            accepted = run_mcp(payload)
            self.assertEqual(accepted.returncode, 0)
            self.assertEqual(accepted.stderr, "")
            self.assertIn("result", json.loads(accepted.stdout))
        for defect, payload in (("unterminated", valid[:-1]), ("oversized", " " + at_cap)):
            with self.subTest(defect=defect):
                refused = run_mcp(payload)
                self.assertEqual(refused.returncode, 2)
                self.assertEqual(refused.stderr, "")
                self.assertNotIn("Traceback", refused.stdout + refused.stderr)
                reply = json.loads(refused.stdout)
                self.assertEqual(sorted(reply), ["error", "id", "jsonrpc"])
                self.assertIsNone(reply["id"])
                assert_recovery_fields(
                    self, reply["error"], -32700, "Invalid frame", REASON_FRAME
                )

    def test_a_request_refusal_still_carries_the_recovery_fields(self):
        # An empty `json_arg` is recoverable: the session stays open and the next
        # request is answered, but the status at EOF reports the refusal.
        result = self.launch(
            [mcp_initialize(), mcp_validate(Path(self.directory) / "absent.json", ident=2),
             {"jsonrpc": "2.0", "id": 3, "method": "ping", "params": {}}]
        )
        self.assertEqual(result.returncode, sdk_mcp_server.EXIT_REFUSED, result.stderr)
        self.assertEqual(result.stderr, "")
        replies = [json.loads(line) for line in result.stdout.splitlines()]
        self.assertEqual([reply["id"] for reply in replies], [1, 2, 3])
        assert_recovery_fields(
            self, replies[1]["error"], -32602, "Invalid params", REASON_DOCUMENT
        )
        self.assertEqual(replies[2]["result"], {})

    def test_an_internal_refusal_carries_the_recovery_fields(self):
        # An id outside the published bound is answered with the internal code
        # before the method runs, and the session status reports the refusal.
        result = run_mcp(mcp_frame({"jsonrpc": "2.0", "id": "x" * 200, "method": "ping"}))
        self.assertEqual(result.returncode, sdk_mcp_server.EXIT_REFUSED)
        self.assertEqual(result.stderr, "")
        self.assertNotIn("Traceback", result.stdout + result.stderr)
        assert_recovery_fields(
            self, json.loads(result.stdout)["error"], -32603, "Response too large", REASON_ID
        )

    def test_a_closed_session_refusal_carries_the_recovery_fields(self):
        result = self.launch([{"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}])
        self.assertEqual(result.returncode, sdk_mcp_server.EXIT_REFUSED, result.stderr)
        self.assertEqual(result.stderr, "")
        assert_recovery_fields(
            self,
            json.loads(result.stdout)["error"],
            -32000,
            "Initialize first",
            "the session has not been initialized",
        )


class MutatedCycleTests(unittest.TestCase):
    """Negative control: the cycle rule is load-bearing for this suite.

    A private copy of the module source has exactly one statement replaced, the
    one that reports a cycle. Nothing else changes, so any behavioural
    difference is attributable to that rule alone.
    """

    CYCLE_STATEMENT = (
        'add("cycle", "cycle through " + " -> ".join(path + [nxt]), "edges")'
    )

    def mutant(self):
        source = Path(wv.__file__).read_text()
        self.assertEqual(source.count(self.CYCLE_STATEMENT), 1)
        mutated = source.replace(self.CYCLE_STATEMENT, "pass")
        module = types.ModuleType("workflow_validate_without_cycle_rule")
        module.__file__ = wv.__file__
        # `dataclass` resolves the defining module through sys.modules.
        sys.modules[module.__name__] = module
        self.addCleanup(sys.modules.pop, module.__name__, None)
        exec(compile(mutated, wv.__file__, "exec"), module.__dict__)
        return module

    def test_removing_the_cycle_rule_accepts_the_crafted_cycle(self):
        mutant = self.mutant()
        errors, digest = mutant.validate_document(crafted_cycle())
        self.assertEqual(errors, [], "the mutant still reported the crafted cycle")
        self.assertRegex(digest, r"\A[a-f0-9]{64}\Z")
        # The rule under test, in the module the suite ships, still refuses it.
        errors, digest = wv.validate_document(crafted_cycle())
        self.assertIsNone(digest)
        self.assertEqual([error.keyword for error in errors], ["cycle"])

    def test_the_mutation_changes_no_other_rule(self):
        mutant = self.mutant()
        for expected, build in GRAPH_RULE_CASES:
            if expected == "cycle":
                continue
            with self.subTest(rule=expected):
                before = [error.keyword for error in wv.validate_document(build())[0]]
                after = [error.keyword for error in mutant.validate_document(build())[0]]
                self.assertEqual(before, after)
                self.assertIn(expected, after)

    def test_removing_the_cycle_rule_keeps_the_disconnected_nodes_unreachable(self):
        # The rule reports a cycle and the reachability pass reports the two
        # nodes independently: removing one must not move the other.
        mutant = self.mutant()
        before = [error.keyword for error in wv.validate_document(crafted_disconnected_cycle())[0]]
        after = [
            error.keyword for error in mutant.validate_document(crafted_disconnected_cycle())[0]
        ]
        self.assertIn("cycle", before)
        self.assertNotIn("cycle", after)
        self.assertEqual(before.count("unreachable"), 2)
        self.assertEqual(after.count("unreachable"), 2)

    def test_the_mutation_keeps_the_published_examples_unchanged(self):
        mutant = self.mutant()
        for case in load_cases():
            with self.subTest(case=case["case"]):
                mine = [error.as_json() for error in wv.validate_document(case["instance"])[0]]
                theirs = [error.as_json() for error in mutant.validate_document(case["instance"])[0]]
                self.assertEqual(mine, theirs)


class MutatedJoinTests(unittest.TestCase):
    """Negative control: the join rule is load-bearing for this suite.

    A private copy of the module source has exactly one statement replaced, the
    one that reports a join contradiction. Nothing else changes, so any
    behavioural difference is attributable to that rule alone.
    """

    JOIN_STATEMENT = (
        'add("impossible-join", f"activating {node_id} would need {clash}", *at(node_id))'
    )

    def mutant(self):
        source = Path(wv.__file__).read_text()
        self.assertEqual(source.count(self.JOIN_STATEMENT), 1)
        mutated = source.replace(self.JOIN_STATEMENT, "pass")
        module = types.ModuleType("workflow_validate_without_join_rule")
        module.__file__ = wv.__file__
        sys.modules[module.__name__] = module
        self.addCleanup(sys.modules.pop, module.__name__, None)
        exec(compile(mutated, wv.__file__, "exec"), module.__dict__)
        return module

    def test_removing_the_join_rule_accepts_the_incompatible_graph(self):
        mutant = self.mutant()
        errors, digest = mutant.validate_document(crafted_incompatible_outcomes())
        self.assertEqual(errors, [], "the mutant still reported the crafted join")
        self.assertRegex(digest, r"\A[a-f0-9]{64}\Z")
        # The rule under test, in the module the suite ships, still refuses it.
        errors, digest = wv.validate_document(crafted_incompatible_outcomes())
        self.assertIsNone(digest)
        self.assertEqual({error.keyword for error in errors}, {"impossible-join"})

    def test_the_mutation_changes_no_other_rule(self):
        mutant = self.mutant()
        for expected, build in GRAPH_RULE_CASES:
            graph = build()
            before = [error.keyword for error in wv.validate_document(graph)[0]]
            if "impossible-join" in before:
                # `branch` and `impossible-join` describe the same unsatisfiable
                # activation from two sides, so those graphs change by design.
                self.assertIn("impossible-join", before)
                continue
            with self.subTest(rule=expected, builder=build.__name__):
                after = [error.keyword for error in mutant.validate_document(graph)[0]]
                self.assertEqual(before, after)
                self.assertIn(expected, after)

    def test_the_mutation_keeps_the_accepted_controls_accepted(self):
        mutant = self.mutant()
        for graph in (base_graph(), crafted_compatible_outcomes()):
            with self.subTest(workflow=graph["workflow_id"]):
                self.assertEqual(wv.validate_document(graph)[0], [])
                self.assertEqual(mutant.validate_document(graph)[0], [])

    def test_the_mutation_keeps_the_published_examples_unchanged(self):
        mutant = self.mutant()
        for case in load_cases():
            with self.subTest(case=case["case"]):
                mine = [error.as_json() for error in wv.validate_document(case["instance"])[0]]
                theirs = [error.as_json() for error in mutant.validate_document(case["instance"])[0]]
                self.assertEqual(mine, theirs)


def with_appended_edge(edge):
    """The accepted graph plus one extra edge; every original edge stays."""
    graph = copy.deepcopy(base_graph())
    graph["edges"].append(copy.deepcopy(edge))
    return graph


# One appended edge per unknown endpoint, each the sole defect of its graph:
# an absent source node, an absent target node, and an absent target port on a
# node that exists.
UNKNOWN_PORT_EDGES = (
    ("missing source node", {"from": "ghost.ready", "to": "desk.start"}, "from", "no node 'ghost'"),
    ("missing target node", {"from": "start.ready", "to": "ghost.start"}, "to", "no node 'ghost'"),
    ("missing target port", {"from": "start.ready", "to": "desk.absent"}, "to", "desk has no input 'absent'"),
)


class UnknownPortEndpointTests(unittest.TestCase):
    """Both endpoints of an edge are checked, not only the source port."""

    def errors(self, document):
        return [error.as_json() for error in wv.validate_document(document)[0]]

    def test_the_accepted_graph_is_the_shared_control(self):
        self.assertEqual(self.errors(base_graph()), [])

    def test_each_unknown_endpoint_is_refused_alone(self):
        index = len(base_graph()["edges"])
        for label, edge, where, detail in UNKNOWN_PORT_EDGES:
            with self.subTest(endpoint=label):
                found = self.errors(with_appended_edge(edge))
                self.assertEqual(len(found), 1, found)
                self.assertEqual(found[0]["keyword"], "unknown-port")
                self.assertEqual(found[0]["path"], f"/edges/{index}/{where}")
                self.assertIn(detail, found[0]["detail"])

    def test_the_cli_refuses_all_three_with_the_invalid_document_code(self):
        directory = tempfile.mkdtemp(prefix="wfv-port-")
        for label, edge, _where, _detail in UNKNOWN_PORT_EDGES:
            with self.subTest(endpoint=label):
                path = write_document(directory, label, with_appended_edge(edge))
                result = run_cli(directory, "--json-arg", str(path))
                self.assertEqual(result.returncode, wv.EXIT_INVALID)
                published = json.loads(result.stdout)["error"]
                self.assertEqual(published["code"], "INVALID_GRAPH")
                self.assertIn("[unknown-port]", published["reason"])


class MutatedUnknownPortRuleTests(unittest.TestCase):
    """Negative control: the unknown-endpoint diagnostics are load-bearing.

    A private copy of the module source drops only the reports whose code is
    `unknown-port`; every other rule and every schema check is untouched. Each
    one-edge contrast is then accepted, so its assertion is red without the
    diagnostic it names.
    """

    ADD_STATEMENT = "        violations.append(ValidationError(_pointer(*path), code, detail))"

    def mutant(self):
        module = mutated_module(
            "workflow_validate_without_unknown_port_rule",
            self.ADD_STATEMENT,
            '        if code != "unknown-port":\n'
            "            violations.append(ValidationError(_pointer(*path), code, detail))",
        )
        self.addCleanup(sys.modules.pop, module.__name__, None)
        return module

    def test_suppressing_the_diagnostic_accepts_every_unknown_endpoint(self):
        mutant = self.mutant()
        for label, edge, _where, _detail in UNKNOWN_PORT_EDGES:
            with self.subTest(endpoint=label):
                errors, digest = mutant.validate_document(with_appended_edge(edge))
                self.assertEqual(errors, [], "the mutant still reported the endpoint")
                self.assertRegex(digest, r"\A[a-f0-9]{64}\Z")

    def test_every_contrast_is_refused_before_the_mutation(self):
        index = len(base_graph()["edges"])
        for label, edge, where, _detail in UNKNOWN_PORT_EDGES:
            with self.subTest(endpoint=label):
                errors, digest = wv.validate_document(with_appended_edge(edge))
                self.assertIsNone(digest)
                self.assertEqual(
                    [(error.keyword, error.path) for error in errors],
                    [("unknown-port", f"/edges/{index}/{where}")],
                )

    def test_the_mutation_changes_no_other_rule(self):
        mutant = self.mutant()
        for expected, build in GRAPH_RULE_CASES:
            graph = build()
            before = wv.validate_document(graph)[0]
            if any(error.keyword == "unknown-port" for error in before):
                # The diagnostics being suppressed are exactly these.
                self.assertIn(expected, [error.keyword for error in before])
                continue
            with self.subTest(rule=expected, builder=build.__name__):
                self.assertEqual(
                    [error.keyword for error in before],
                    [error.keyword for error in mutant.validate_document(graph)[0]],
                )
                self.assertIn(expected, [error.keyword for error in before])

    def test_the_mutation_keeps_the_accepted_graph_and_the_examples(self):
        mutant = self.mutant()
        self.assertEqual(mutant.validate_document(base_graph())[0], [])
        for case in load_cases():
            with self.subTest(case=case["case"]):
                mine = wv.validate_document(case["instance"])[0]
                theirs = mutant.validate_document(case["instance"])[0]
                self.assertEqual(
                    [error.keyword for error in mine],
                    [error.keyword for error in theirs],
                )


def mutated_module(name, statement, replacement, source_file=None):
    """Load a private copy of a module with exactly one statement replaced.

    The statement must occur once, so any behavioural difference between the two
    modules is attributable to that one statement alone. `source_file` defaults
    to the validator; the launcher's copy also needs `__package__`, because it
    imports its sibling through the package it lives in.
    """
    source_file = wv.__file__ if source_file is None else source_file
    source = Path(source_file).read_text()
    count = source.count(statement)
    if count != 1:
        raise AssertionError(f"{statement!r} occurs {count} times in {source_file}")
    module = types.ModuleType(name)
    module.__file__ = source_file
    module.__package__ = "metaviewer_agents"
    # `dataclass` resolves the defining module through sys.modules.
    sys.modules[module.__name__] = module
    exec(compile(source.replace(statement, replacement), source_file, "exec"), module.__dict__)
    return module


class MutatedCheckpointSlotRuleTests(unittest.TestCase):
    """Negative control: the checkpoint-slot comparison is load-bearing.

    A private copy of the module source has exactly one guard replaced, the one
    that compares a checkpoint's slot source with the approval's. Nothing else
    changes, so any behavioural difference is attributable to that comparison.
    """

    SLOT_GUARD = "if approved_slot != checkpoint_slot:"

    def mutant(self):
        module = mutated_module(
            "workflow_validate_without_checkpoint_slot_rule", self.SLOT_GUARD, "if False:"
        )
        self.addCleanup(sys.modules.pop, module.__name__, None)
        return module

    def test_suppressing_the_comparison_accepts_the_unconsumed_checkpoint(self):
        mutant = self.mutant()
        errors, digest = mutant.validate_document(crafted_unconsumed_checkpoint_slot())
        self.assertEqual(errors, [], "the mutant still compared the checkpoint slot")
        self.assertRegex(digest, r"\A[a-f0-9]{64}\Z")
        # The comparison under test, in the module the suite ships, refuses it.
        errors, digest = wv.validate_document(crafted_unconsumed_checkpoint_slot())
        self.assertIsNone(digest)
        self.assertEqual([error.keyword for error in errors], ["checkpoint-slot"])

    def test_the_mutation_drops_only_that_diagnostic_from_the_consumed_case(self):
        before = [error.keyword for error in wv.validate_document(crafted_checkpoint_slot())[0]]
        after = [error.keyword for error in self.mutant().validate_document(crafted_checkpoint_slot())[0]]
        self.assertEqual(before, ["checkpoint-slot", "approval-correlation"])
        self.assertEqual(after, ["approval-correlation"])

    def test_the_mutation_changes_no_other_rule(self):
        mutant = self.mutant()
        for expected, build in GRAPH_RULE_CASES:
            graph = build()
            before = wv.validate_document(graph)[0]
            if any("slotted from" in error.detail for error in before):
                self.assertIn("checkpoint-slot", [error.keyword for error in before])
                continue
            with self.subTest(rule=expected, builder=build.__name__):
                self.assertEqual(
                    [error.keyword for error in before],
                    [error.keyword for error in mutant.validate_document(graph)[0]],
                )
                self.assertIn(expected, [error.keyword for error in before])

    def test_the_mutation_keeps_the_published_examples_unchanged(self):
        mutant = self.mutant()
        for case in load_cases():
            with self.subTest(case=case["case"]):
                mine = [error.as_json() for error in wv.validate_document(case["instance"])[0]]
                theirs = [error.as_json() for error in mutant.validate_document(case["instance"])[0]]
                self.assertEqual(mine, theirs)


class MutatedSlotRuleTests(unittest.TestCase):
    """Negative control: the shared-slot comparison is load-bearing.

    A private copy of the module source has exactly one guard replaced, the one
    that requires the approval, the checkpoint and the edit of one verified edit
    to read their slot from the same source. Nothing else changes.
    """

    SHARED_SLOT_GUARD = "if len(slot_sources) != 1:"

    def mutant(self):
        module = mutated_module(
            "workflow_validate_without_shared_slot_rule", self.SHARED_SLOT_GUARD, "if False:"
        )
        self.addCleanup(sys.modules.pop, module.__name__, None)
        return module

    def test_suppressing_the_comparison_accepts_the_rewired_edit(self):
        mutant = self.mutant()
        errors, digest = mutant.validate_document(crafted_edit_slot_rewire())
        self.assertEqual(errors, [], "the mutant still compared the slot sources")
        self.assertRegex(digest, r"\A[a-f0-9]{64}\Z")
        # The comparison under test, in the module the suite ships, refuses it.
        errors, digest = wv.validate_document(crafted_edit_slot_rewire())
        self.assertIsNone(digest)
        self.assertEqual([error.keyword for error in errors], ["approval-correlation"])
        self.assertIn("do not share one slot source", errors[0].detail)

    def test_the_mutation_changes_no_other_rule(self):
        mutant = self.mutant()
        for expected, build in GRAPH_RULE_CASES:
            graph = build()
            before = wv.validate_document(graph)[0]
            if any("do not share one slot source" in error.detail for error in before):
                # The comparison being suppressed is exactly this diagnostic.
                self.assertEqual(
                    [error.keyword for error in before].count("approval-correlation"), 1
                )
                continue
            with self.subTest(rule=expected, builder=build.__name__):
                self.assertEqual(
                    [error.keyword for error in before],
                    [error.keyword for error in mutant.validate_document(graph)[0]],
                )
                self.assertIn(expected, [error.keyword for error in before])

    def test_the_mutation_keeps_the_two_slot_control_accepted(self):
        mutant = self.mutant()
        self.assertEqual(wv.validate_document(crafted_two_slots())[0], [])
        self.assertEqual(mutant.validate_document(crafted_two_slots())[0], [])

    def test_the_mutation_keeps_the_published_examples_unchanged(self):
        mutant = self.mutant()
        for case in load_cases():
            with self.subTest(case=case["case"]):
                mine = [error.as_json() for error in wv.validate_document(case["instance"])[0]]
                theirs = [error.as_json() for error in mutant.validate_document(case["instance"])[0]]
                self.assertEqual(mine, theirs)


class MutatedDefaultRuleTests(unittest.TestCase):
    """Negative control: default-reference validation is load-bearing.

    A private copy of the module source has exactly one loop iterable replaced,
    the one that checks `defaults.agent_id` and `defaults.profile_id` against
    the declared inputs. Nothing else changes.
    """

    DEFAULT_LOOP = 'for key, wanted in (("agent_id", "agent_id"), ("profile_id", "profile_id")):'

    def mutant(self):
        module = mutated_module(
            "workflow_validate_without_default_reference_rule",
            self.DEFAULT_LOOP,
            "for key, wanted in ():",
        )
        self.addCleanup(sys.modules.pop, module.__name__, None)
        return module

    def test_suppressing_the_check_accepts_both_bad_references(self):
        mutant = self.mutant()
        for build in (crafted_default_agent_absent, crafted_default_profile_type):
            with self.subTest(builder=build.__name__):
                errors, digest = mutant.validate_document(build())
                self.assertEqual(errors, [], "the mutant still checked the default")
                self.assertRegex(digest, r"\A[a-f0-9]{64}\Z")
                # The check under test, in the module the suite ships, refuses it.
                errors, digest = wv.validate_document(build())
                self.assertIsNone(digest)
                self.assertEqual([error.keyword for error in errors], ["input-ref"])

    def test_the_mutation_changes_no_other_rule(self):
        mutant = self.mutant()
        changed = {crafted_default_agent_absent, crafted_default_profile_type}
        for expected, build in GRAPH_RULE_CASES:
            graph = build()
            before = [error.keyword for error in wv.validate_document(graph)[0]]
            if build in changed:
                self.assertEqual(before, ["input-ref"])
                self.assertEqual(mutant.validate_document(graph)[0], [])
                continue
            with self.subTest(rule=expected, builder=build.__name__):
                self.assertEqual(
                    before, [error.keyword for error in mutant.validate_document(graph)[0]]
                )
                self.assertIn(expected, before)

    def test_the_mutation_keeps_the_published_examples_unchanged(self):
        mutant = self.mutant()
        for case in load_cases():
            with self.subTest(case=case["case"]):
                mine = [error.as_json() for error in wv.validate_document(case["instance"])[0]]
                theirs = [error.as_json() for error in mutant.validate_document(case["instance"])[0]]
                self.assertEqual(mine, theirs)


class InterruptTests(unittest.TestCase):
    """A cancellation is a closed refusal, not an interpreter traceback.

    `KeyboardInterrupt` is not an `Exception`, so it bypasses every handler the
    reader and the validator sit behind: the run used to die with the signal's
    own status, a traceback on stderr and no record anywhere. These cases send a
    real `SIGINT` to a real subprocess and assert the documented record, the
    documented status and an unmixed pair of streams.
    """

    # Validating this chain takes about 1.2 s [MEASURED] and it still fits the
    # 1 MiB input cap, so an external signal at 0.35 s lands inside the run with
    # a wide margin on a slower machine, and at 0.15 s on a faster one.
    INTERRUPT_CHAIN = 9000

    def setUp(self):
        self.directory = tempfile.mkdtemp(prefix="wfv-int-")

    def assert_cancelled(self, result):
        """Assert the closed cancellation record and its documented status."""
        # The published number and reason are pinned literally: comparing them
        # against the module's own constant would let either one drift in both
        # the producer and the test at once.
        self.assertEqual(result.returncode, CANCELLED_STATUS, result.stdout + result.stderr)
        self.assertEqual(wv.EXIT_INTERRUPTED, CANCELLED_STATUS)
        self.assertEqual(sdk_mcp_server.EXIT_INTERRUPTED, CANCELLED_STATUS)
        self.assertEqual(result.stdout, "")
        self.assertEqual(result.stderr.count("\n"), 1)
        self.assertNotIn("Traceback", result.stderr)
        self.assertNotIn("KeyboardInterrupt", result.stderr)
        record = json.loads(result.stderr)
        self.assertEqual(
            sorted(record),
            ["code", "next_command", "reason", "retry_after", "verdict"],
        )
        self.assertEqual(record["verdict"], "refuse")
        self.assertEqual(record["code"], "cancelled")
        self.assertEqual(record["reason"], CANCELLED_REASON)
        self.assertIsNone(record["retry_after"])
        self.assertIsNone(record["next_command"])

    def test_an_external_sigint_during_validation_is_a_closed_refusal(self):
        path = write_document(
            self.directory, "interrupt-external", deep_chain(self.INTERRUPT_CHAIN)
        )
        for delay in (0.35, 0.15):
            result = run_cli_with_sigint(path, delay)
            if result.returncode == wv.EXIT_INTERRUPTED:
                self.assert_cancelled(result)
                return
            # The document was validated before the signal arrived: the window
            # never opened, so the attempt proves nothing and is retried earlier.
            self.assertEqual(result.stderr, "", result.stderr)
            self.assertIn(
                result.returncode,
                (wv.EXIT_OK, wv.EXIT_INVALID),
                f"undocumented outcome for a signal at {delay}s: {result.returncode}",
            )
        self.fail(
            "the interrupt never landed inside the run; "
            f"raise InterruptTests.INTERRUPT_CHAIN above {self.INTERRUPT_CHAIN}"
        )

    def test_a_sigint_delivered_inside_the_reader_is_a_closed_refusal(self):
        path = write_document(self.directory, "interrupt-reader", base_graph())
        self.assert_cancelled(run_cli_with_self_signal(path, "read_document"))

    def test_a_sigint_delivered_inside_the_validator_is_a_closed_refusal(self):
        path = write_document(self.directory, "interrupt-validator", base_graph())
        self.assert_cancelled(run_cli_with_self_signal(path, "validate_document"))

    def test_the_same_document_without_a_signal_keeps_the_published_codes(self):
        # Control: the external-signal case changes exactly one variable, the
        # signal, so the same command and document must still print a Revision.
        path = write_document(
            self.directory, "interrupt-control", deep_chain(self.INTERRUPT_CHAIN)
        )
        result = run_cli(self.directory, "--json-arg", str(path), timeout=120)
        self.assertEqual(result.returncode, wv.EXIT_OK, result.stdout + result.stderr)
        self.assertEqual(result.stderr, "")
        payload = json.loads(result.stdout)
        self.assertTrue(payload["ok"])
        self.assertRegex(payload["result"]["revision_sha256"], r"\A[a-f0-9]{64}\Z")

    def test_an_external_sigint_at_the_launcher_is_a_closed_status(self):
        # The launcher already answered the cancellation with its own status;
        # the reply it owed must not follow the signal, whole or in part.
        path = write_document(
            self.directory, "interrupt-launcher", deep_chain(self.INTERRUPT_CHAIN)
        )
        for delay in (0.35, 0.15):
            result = run_launcher_with_sigint(path, delay)
            if result.returncode == sdk_mcp_server.EXIT_INTERRUPTED:
                self.assertEqual(result.stdout, "")
                self.assertEqual(result.stderr, "")
                return
            # Validated before the signal: retry earlier, never accept silently.
            self.assertEqual(result.stderr, "", result.stderr)
            self.assertEqual(result.returncode, 0, result.stdout)
        self.fail(
            "the interrupt never landed inside the launcher; "
            f"raise InterruptTests.INTERRUPT_CHAIN above {self.INTERRUPT_CHAIN}"
        )


class CancellationBoundaryTests(unittest.TestCase):
    """A cancellation is final, and a repeated one cannot rewrite the outcome.

    `InterruptTests` covers the first signal. These cases cover the two states
    around it: a caller that signals again while the refusal is being written,
    and a signal that lands once the verdict already reached stdout. Both used
    to publish a raw traceback, a signal death or two contradictory outcomes.
    """

    def setUp(self):
        self.directory = tempfile.mkdtemp(prefix="wfv-cancel-")

    def test_a_repeated_sigint_cannot_break_the_cancellation_handler(self):
        # The child fills its own stderr pipe before it starts, so the refusal
        # write blocks and the extra signals land inside the handler and in the
        # teardown that follows it. Measured on the parent: status -2 and a raw
        # `KeyboardInterrupt` traceback; with the boundary ignoring a later
        # signal, one record and the published status.
        path = write_document(self.directory, "repeat-fifo", base_graph())
        for delays in ((0.30, 0.10, 0.10, 0.10), (0.20, 0.05, 0.05)):
            with self.subTest(delays=delays):
                result = run_cli_with_repeated_sigint(path, delays)
                self.assertEqual(
                    result.returncode,
                    CANCELLED_STATUS,
                    result.stdout + result.stderr[-400:],
                )
                self.assertEqual(result.stdout, "")
                self.assertNotIn("Traceback", result.stderr)
                self.assertNotIn("KeyboardInterrupt", result.stderr)
                records = [
                    line for line in result.stderr.splitlines() if line.startswith("{")
                ]
                self.assertEqual(len(records), 1, result.stderr[-400:])
                assert_closed_record(self, records[0], "cancelled", CANCELLED_REASON)

    def test_a_buffered_record_is_discarded_not_published(self):
        # A verdict written but not yet flushed is exactly the state the
        # cancellation handler has to retract. The child keeps a real buffered
        # fd 1 and calls the production handler as the executable, which owns
        # that buffer, so a handler that flushes before it redirects would
        # publish the half record instead of dropping it. The imported caller
        # owns no such bytes and is covered by `CallerOutputStreamTests`.
        program = (
            "import io, sys\n"
            "sys.path.insert(0, '.')\n"
            "from metaviewer_agents import workflow_validate\n"
            "out = io.TextIOWrapper(io.BufferedWriter(io.FileIO(1, 'w')), write_through=False)\n"
            "sys.stdout = out\n"
            "out.write('{\"ok\":true,\"result\":{\"revision_sha256\":\"')\n"
            "raise SystemExit(workflow_validate._interrupted(owns_streams=True))\n"
        )
        result = subprocess.run(
            [sys.executable, "-B", "-c", program],
            cwd=str(ROOT),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=30,
        )
        self.assertEqual(result.returncode, CANCELLED_STATUS, result.stderr)
        self.assertEqual(result.stdout, "", repr(result.stdout))
        assert_closed_record(self, result.stderr, "cancelled", CANCELLED_REASON)

    def test_a_signal_after_the_verdict_keeps_the_verdict(self):
        # The signal lands after the caller could already read the Revision, so
        # the verdict is final: no `cancelled` record contradicts it and the
        # status reports the verdict itself.
        path = write_document(self.directory, "after-verdict", base_graph())
        result = run_cli_with_signal_after_the_verdict(path)
        self.assertEqual(result.returncode, wv.EXIT_OK, result.stdout + result.stderr)
        self.assertEqual(result.stderr, "")
        payload = json.loads(result.stdout)
        self.assertTrue(payload["ok"])
        self.assertRegex(payload["result"]["revision_sha256"], r"\A[a-f0-9]{64}\Z")

    def test_a_signal_after_a_refused_verdict_keeps_the_refusal(self):
        path = write_document(self.directory, "after-refusal", crafted_cycle())
        result = run_cli_with_signal_after_the_verdict(path)
        self.assertEqual(result.returncode, wv.EXIT_INVALID, result.stdout + result.stderr)
        self.assertEqual(result.stderr, "")
        payload = json.loads(result.stdout)
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["error"]["code"], "INVALID_GRAPH")

    def test_the_launcher_leaves_an_idle_session_on_a_cancellation(self):
        # No frame is in flight and the caller keeps stdin open. The process has
        # to leave on its own with the published status, not wait for a close
        # that may never come.
        result = run_launcher_without_closing_stdin()
        self.assertEqual(
            result.returncode,
            CANCELLED_STATUS,
            "the launcher did not leave an idle session: "
            f"status={result.returncode!r} stdout={result.stdout!r}",
        )
        self.assertEqual(result.stdout, "")
        self.assertEqual(result.stderr, "")


class VerdictDeliveryTests(unittest.TestCase):
    """A verdict that cannot be delivered is a closed refusal, not a bare status.

    `EXIT_USAGE` with both streams empty is indistinguishable from a silent
    crash, so the delivery failure carries the same five fields as every other
    local refusal, and it does so for an accepted and a refused document alike.
    """

    def setUp(self):
        self.directory = tempfile.mkdtemp(prefix="wfv-deliver-")

    def argv(self, path):
        return [
            sys.executable,
            "-B",
            "-m",
            "metaviewer_agents.mvctl",
            "workflow",
            "validate",
            "--json-arg",
            str(path),
        ]

    def test_a_full_output_device_is_a_closed_refusal(self):
        for name, document in (("valid", base_graph()), ("cycle", crafted_cycle())):
            with self.subTest(document=name):
                path = write_document(self.directory, name, document)
                with open("/dev/full", "w", encoding="utf-8") as full:
                    result = subprocess.run(
                        self.argv(path),
                        cwd=str(ROOT),
                        stdout=full,
                        stderr=subprocess.PIPE,
                        text=True,
                        timeout=60,
                    )
                self.assertEqual(result.returncode, wv.EXIT_USAGE, result.stderr)
                assert_closed_record(
                    self, result.stderr, "internal_error", UNDELIVERABLE_REASON
                )

    def test_a_delivered_verdict_is_unchanged(self):
        # Control: the same commands with a usable stdout keep 0 and 3 and never
        # print the delivery record.
        valid = write_document(self.directory, "control-valid", base_graph())
        accepted = run_cli(self.directory, "--json-arg", str(valid), timeout=60)
        self.assertEqual(accepted.returncode, wv.EXIT_OK)
        self.assertEqual(accepted.stderr, "")
        refused = write_document(self.directory, "control-cycle", crafted_cycle())
        turned_down = run_cli(self.directory, "--json-arg", str(refused), timeout=60)
        self.assertEqual(turned_down.returncode, wv.EXIT_INVALID)
        self.assertEqual(turned_down.stderr, "")


class SchemaLoaderTests(unittest.TestCase):
    """The vendored schema is read and compiled fail-closed.

    A FIFO where the schema should be has to fail closed instead of parking the
    boundary until a writer appears, and a keyword this validator does not
    implement has to fail compilation instead of being skipped in silence.
    """

    def setUp(self):
        self.directory = Path(tempfile.mkdtemp(prefix="wfv-schema-"))

    def test_an_idle_fifo_schema_is_refused_without_blocking(self):
        fifo = self.directory / "schema.json"
        os.mkfifo(fifo)
        program = (
            "import sys\n"
            "sys.path.insert(0, '.')\n"
            "from pathlib import Path\n"
            "from metaviewer_agents import workflow_validate\n"
            "try:\n"
            f"    workflow_validate.load_schema(Path({str(fifo)!r}))\n"
            "except ValueError as error:\n"
            "    print('refused', error)\n"
            "else:\n"
            "    print('loaded')\n"
        )
        result = subprocess.run(
            [sys.executable, "-B", "-c", program],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(
            result.stdout.strip(), "refused workflow schema is unavailable", result.stderr
        )
        self.assertEqual(result.stderr, "")

    def test_an_unimplemented_keyword_fails_compilation(self):
        with self.assertRaises(ValueError):
            wv.SchemaValidator({"type": "object", "exclusiveMaximum": 3})
        with self.assertRaises(ValueError):
            wv.SchemaValidator(
                {"type": "object", "dependentSchemas": {"a": {"required": ["b"]}}}
            )
        # Control: the same shapes with implemented keywords compile, so the
        # refusal is about the keyword and not about the schema object.
        wv.SchemaValidator({"type": "object", "maximum": 3})
        wv.SchemaValidator(
            {"type": "object", "properties": {"a": {"type": "string"}}}
        )

    def test_every_vendored_schema_compiles(self):
        for path in sorted(SCHEMA_DIR.glob("*.schema.json")):
            with self.subTest(schema=path.name):
                wv.SchemaValidator(json.loads(path.read_text()))


class IdleFifoInputTests(unittest.TestCase):
    """An input that can never deliver a byte is refused, not waited on.

    The reader opens non-blocking and checks the handle type, so an idle FIFO
    costs a closed refusal at both entry points. A reader without that guard
    parks the CLI and pins the launcher's frame read until a writer appears,
    which is the availability safeguard these cases hold down.
    """

    def setUp(self):
        self.directory = self.enterContext(tempfile.TemporaryDirectory(prefix="wfv-fifo-"))
        self.fifo = Path(self.directory) / "document.json"
        os.mkfifo(self.fifo)

    def test_the_cli_refuses_an_idle_fifo_document(self):
        result = run_cli(self.directory, "--json-arg", str(self.fifo), timeout=2)
        self.assertEqual(result.returncode, wv.EXIT_USAGE, result.stderr)
        self.assertEqual(result.stdout, "")
        assert_closed_record(self, result.stderr, "input_error", "invalid input file")

    def test_without_the_nonblocking_open_the_reader_parks(self):
        # Negative contrast: remove only `O_NONBLOCK`. Opening this FIFO then
        # waits for a writer that never comes, which the watchdog records; the
        # shipped reader answers at once and the two entry-point cases above
        # hold that answer inside their own bounds.
        prefix = _private_module(
            "workflow_validate",
            "workflow_validate_blocking_open",
            "os.open(name, flags | os.O_NONBLOCK)",
            "os.open(name, flags)",
        )
        program = prefix + (
            "import sys\n"
            f"mutant.read_document({str(self.fifo)!r})\n"
        )
        process = subprocess.Popen(
            [sys.executable, "-B", "-c", program],
            cwd=str(ROOT),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        try:
            try:
                process.wait(timeout=3)
                status = process.returncode
            except subprocess.TimeoutExpired:
                status = None
                process.kill()
                process.wait(timeout=10)
        finally:
            if process.poll() is None:
                process.kill()
                process.wait(timeout=10)
            for stream in (process.stdout, process.stderr):
                stream.close()
        self.assertIsNone(status, "the mutant answered without waiting for a writer")
        started = time.time()
        with self.assertRaises(wv.InputError):
            wv.read_document(self.fifo)
        self.assertLess(time.time() - started, 1.0, "the shipped reader parked")

    def test_the_launcher_refuses_an_idle_fifo_document(self):
        payload = mcp_frame(mcp_initialize()) + mcp_frame(mcp_validate(self.fifo))
        result = run_mcp(payload, timeout=2)
        self.assertEqual(result.returncode, sdk_mcp_server.EXIT_REFUSED, result.stderr)
        self.assertEqual(result.stderr, "")
        frames = [json.loads(line) for line in result.stdout.splitlines()]
        self.assertEqual(frames[0]["id"], 1)
        assert_recovery_fields(
            self,
            frames[1]["error"],
            -32602,
            sdk_mcp_server._TEXT_INVALID_PARAMS,
            sdk_mcp_server._REASON_DOCUMENT,
        )


class BoundaryGuardTests(unittest.TestCase):
    """Every retained boundary guard is exercised on its own.

    `CliContractTests` injects one failure at the validator. The CLI reader, the
    launcher's session loop and the launcher's own exit path are separate seams,
    and `Server.call_tool` translates its families before `Server.handle` ever
    runs, so a shared end-to-end case cannot show which guard answered. Each
    guard also carries a private-copy control that removes only it, so a guard
    that stops being load-bearing turns the associated assertion red.
    """

    READER_GUARD = (
        "    except Exception:\n"
        "        # A reader failure outside the anticipated families is still a closed\n"
        "        # refusal: the boundary publishes `internal_error`, never a trace.\n"
        '        _usage_refusal("internal_error", "validation could not complete", owns_streams)\n'
        "        return EXIT_USAGE\n"
    )
    CALL_TOOL_GUARD = (
        "        except Exception:\n"
        "            # Every leak keeps its closed local shape, including the families\n"
        "            # no handler anticipates; the caller never sees a trace.\n"
        "            raise _TransportError(_ERR_INTERNAL, _REASON_INTERNAL) from None\n"
    )
    MAIN_GUARD = (
        "    except Exception:\n"
        "        # No exit path may emit an interpreter trace. A stream failure and a\n"
        "        # failure no handler anticipated both leave the caller without the reply\n"
        "        # it was owed, which the stdio contract reports as `EXIT_WRITE_FAILED`.\n"
        "        return EXIT_WRITE_FAILED\n"
    )

    def setUp(self):
        self.directory = tempfile.mkdtemp(prefix="wfv-guard-")
        self.path = write_document(self.directory, "valid", base_graph())

    def injected(self, module, name):
        """Patch one callable of `module` with a fixed failure, for one call."""

        def boom(*arguments, **keywords):
            raise RuntimeError("injected boundary failure")

        original = getattr(module, name)
        setattr(module, name, boom)
        self.addCleanup(setattr, module, name, original)
        return boom

    def test_an_unexpected_reader_failure_is_a_closed_internal_refusal(self):
        for exception in ("RuntimeError", "OSError"):
            with self.subTest(exception=exception):
                result = run_cli_with_injected_failure(exception, self.path, "read_document")
                self.assertEqual(result.returncode, wv.EXIT_USAGE, result.stdout + result.stderr)
                self.assertEqual(result.stdout, "")
                self.assertEqual(result.stderr.count("\n"), 1)
                self.assertNotIn("Traceback", result.stderr)
                record = json.loads(result.stderr)
                self.assertEqual(record["code"], "internal_error")
                self.assertIsNone(record["retry_after"])
                self.assertIsNone(record["next_command"])

    def test_removing_the_reader_guard_lets_the_failure_escape(self):
        mutant = mutated_module(
            "workflow_validate_without_reader_guard", self.READER_GUARD, ""
        )
        self.addCleanup(sys.modules.pop, mutant.__name__, None)
        self.injected(mutant, "read_document")
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(RuntimeError):
                mutant.run(["validate", "--json-arg", str(self.path)])
            # Control: the shipped module answers the same injection, so the
            # difference is attributable to the guard alone.
            self.injected(wv, "read_document")
            self.assertEqual(
                wv.run(["validate", "--json-arg", str(self.path)]), wv.EXIT_USAGE
            )

    def test_call_tool_translates_each_failure_family_itself(self):
        server = sdk_mcp_server.create_server()

        def raising(exception):
            def boom(*arguments, **keywords):
                raise exception

            return boom

        cases = (
            ("call_mcp_tool", RuntimeError("x"), -32603, sdk_mcp_server._TEXT_INTERNAL,
             sdk_mcp_server._REASON_INTERNAL),
            ("call_mcp_tool", wv.InputError("x"), -32602,
             sdk_mcp_server._TEXT_INVALID_PARAMS, sdk_mcp_server._REASON_DOCUMENT),
            ("validate_mcp_arguments", wv.ArgumentError("x"), -32602,
             sdk_mcp_server._TEXT_INVALID_PARAMS, sdk_mcp_server._REASON_ARGUMENTS),
        )
        for name, exception, code, text, reason in cases:
            with self.subTest(name=name, exception=type(exception).__name__):
                original = getattr(wv, name)
                setattr(wv, name, raising(exception))
                try:
                    with self.assertRaises(sdk_mcp_server._TransportError) as raised:
                        asyncio.run(
                            server.call_tool(
                                "workflow_validate", {"json_arg": str(self.path)}
                            )
                        )
                finally:
                    setattr(wv, name, original)
                self.assertEqual(raised.exception.code, code)
                self.assertEqual(raised.exception.text, text)
                self.assertEqual(raised.exception.reason, reason)

    def test_removing_the_call_tool_guard_lets_the_failure_escape(self):
        # `Server.handle` turns any `_TransportError` into the same `-32603`
        # reply, so only a direct call can show that `call_tool` itself owns the
        # translation of a family it does not anticipate.
        mutant = mutated_module(
            "sdk_mcp_server_without_call_tool_guard",
            self.CALL_TOOL_GUARD,
            "",
            source_file=sdk_mcp_server.__file__,
        )
        self.addCleanup(sys.modules.pop, mutant.__name__, None)
        self.injected(wv, "call_mcp_tool")
        with self.assertRaises(RuntimeError):
            asyncio.run(
                mutant.create_server().call_tool(
                    "workflow_validate", {"json_arg": str(self.path)}
                )
            )
        with self.assertRaises(sdk_mcp_server._TransportError) as raised:
            asyncio.run(
                sdk_mcp_server.create_server().call_tool(
                    "workflow_validate", {"json_arg": str(self.path)}
                )
            )
        self.assertEqual(raised.exception.code, -32603)
        self.assertEqual(raised.exception.reason, sdk_mcp_server._REASON_INTERNAL)

    def test_a_session_failure_outside_the_handler_is_a_closed_status(self):
        result = run_launcher_with_injected_failure(
            mcp_frame(mcp_initialize()), exception="RuntimeError", target="serve"
        )
        self.assertEqual(
            result.returncode, sdk_mcp_server.EXIT_WRITE_FAILED, result.stdout + result.stderr
        )
        self.assertEqual(result.stdout, "")
        self.assertEqual(result.stderr, "")

    def test_removing_the_main_guard_lets_the_failure_escape(self):
        mutant = mutated_module(
            "sdk_mcp_server_without_main_guard",
            self.MAIN_GUARD,
            "",
            source_file=sdk_mcp_server.__file__,
        )
        self.addCleanup(sys.modules.pop, mutant.__name__, None)

        def boom(*arguments, **keywords):
            raise RuntimeError("injected session failure")

        mutant.serve = boom
        with self.assertRaises(RuntimeError):
            mutant.main()
        # Control: the shipped launcher answers the same failure with its
        # status and no output. A `StringIO` keeps a real descriptor untouched.
        original = sdk_mcp_server.serve
        sdk_mcp_server.serve = boom
        stdout = sys.stdout
        sys.stdout = io.StringIO()
        try:
            status = sdk_mcp_server.main()
        finally:
            sdk_mcp_server.serve = original
            sys.stdout = stdout
        self.assertEqual(status, sdk_mcp_server.EXIT_WRITE_FAILED)


def _private_module(module, name, statement, replacement):
    """Code that builds one private module copy inside a child interpreter.

    The statement must occur once, so any difference between the child's two
    modules is attributable to that statement alone.
    """
    return (
        "import pathlib, sys, types\n"
        f"from metaviewer_agents import {module} as origin\n"
        "source = pathlib.Path(origin.__file__).read_text()\n"
        f"count = source.count({statement!r})\n"
        "if count != 1:\n"
        "    raise SystemExit('mutation does not apply: ' + str(count))\n"
        f"mutant = types.ModuleType({name!r})\n"
        "mutant.__file__ = origin.__file__\n"
        "mutant.__package__ = 'metaviewer_agents'\n"
        "sys.modules[mutant.__name__] = mutant\n"
        "exec(compile(source.replace("
        + repr(statement)
        + ", "
        + repr(replacement)
        + "), mutant.__file__, 'exec'), mutant.__dict__)\n"
    )


def _full_pipe_child(module, invocation, ready, prefix=""):
    """A child that announces the delivery wait, then runs one CLI call.

    The announcement happens inside `_defer_sigint`, after the boundary holds the
    mask, so the signal always lands in the window the case is about. It is the
    one seam both contrast mutants still reach: removing the poll and removing the
    whole wait each leave `_defer_sigint` in place.
    """
    return (
        "import os, signal, sys\n"
        f"{prefix}"
        f"real_defer = {module}._defer_sigint\n"
        "announced = []\n"
        "def defer_and_announce():\n"
        "    mask = real_defer()\n"
        "    if not announced:\n"
        f"        open({str(ready)!r}, 'w').write('ready')\n"
        "        announced.append(True)\n"
        "    return mask\n"
        f"{module}._defer_sigint = defer_and_announce\n"
        f"raise SystemExit({invocation})\n"
    )


def run_full_stdout_case(program, ready, timeout=8):
    """Run a child whose stdout pipe is already full when it starts.

    The pipe is filled here rather than by a writer thread inside the child. A
    second thread keeps an unblocked `SIGINT` mask, so the kernel hands it the
    signal and the boundary's own pending-signal poll is never consulted; with
    one thread and a full pipe, only that poll can answer a cancel, and only
    after the boundary holds the mask.
    """
    read_fd, write_fd = os.pipe()
    os.set_blocking(write_fd, False)
    while True:
        try:
            os.write(write_fd, b"#" * 4096)
        except BlockingIOError:
            break
    # The child must block in its own write, so the descriptor is handed over in
    # blocking mode; only the fill above needed the non-blocking flag.
    os.set_blocking(write_fd, True)
    process = subprocess.Popen(
        [sys.executable, "-B", "-c", program],
        cwd=str(ROOT),
        stdout=write_fd,
        stderr=subprocess.PIPE,
        text=True,
    )
    os.close(write_fd)
    try:
        deadline = time.time() + 15
        while not ready.exists() and time.time() < deadline and process.poll() is None:
            time.sleep(0.02)
        if not ready.exists():
            raise AssertionError("the child never signalled the delivery wait")
        time.sleep(0.3)
        process.send_signal(signal.SIGINT)
        try:
            status = process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            status = None
            process.kill()
            process.wait(timeout=10)
        error = process.stderr.read()
    finally:
        if process.poll() is None:
            process.kill()
            process.wait(timeout=10)
        process.stderr.close()
    drained = []
    while True:
        chunk = os.read(read_fd, 1 << 16)
        if not chunk:
            break
        drained.append(chunk)
    os.close(read_fd)
    return subprocess.CompletedProcess(
        args=process.args,
        returncode=status,
        stdout=b"".join(drained).decode("latin-1"),
        stderr=error,
    )


def run_cli_with_unexpected_delivery_failure(path):
    """Run the real CLI with a stdout whose `write` raises `RuntimeError`."""
    program = (
        "import sys\n"
        "from metaviewer_agents import mvctl\n"
        "class Broken:\n"
        "    def write(self, payload):\n"
        "        raise RuntimeError('injected delivery failure')\n"
        "    def flush(self):\n"
        "        raise RuntimeError('injected delivery failure')\n"
        "sys.stdout = Broken()\n"
        "raise SystemExit(mvctl.main(['workflow', 'validate', '--json-arg', "
        f"{str(path)!r}], owns_streams=True))\n"
    )
    return subprocess.run(
        [sys.executable, "-B", "-c", program],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        timeout=30,
    )


def run_inprocess_handler_case(path, prefix="runner = mvctl\npatched = wv\n", call=None):
    """Run one in-process caller twice and report its retained `SIGINT` handler.

    The child installs its own handler, calls the boundary once successfully and
    once while a real signal is delivered inside the reader, then signals itself
    a third time: only a restored disposition lets the caller's handler run. The
    prefix binds `runner` (the entry point under test) and `patched` (the module
    whose `read_document` the cancellation replaces).
    """
    call = call or "runner.main(['workflow', 'validate', '--json-arg', valid])"
    program = (
        "import json, os, signal, sys\n"
        "from metaviewer_agents import mvctl, workflow_validate as wv\n"
        "valid, report = sys.argv[1], sys.argv[2]\n"
        f"{prefix}"
        "calls = []\n"
        "def handler(signum, frame):\n"
        "    calls.append(signum)\n"
        "signal.signal(signal.SIGINT, handler)\n"
        f"success = {call}\n"
        "kept_success = signal.getsignal(signal.SIGINT) is handler\n"
        "real = patched.read_document\n"
        "def interrupt_once(*arguments, **keywords):\n"
        "    os.kill(os.getpid(), signal.SIGINT)\n"
        "    return real(*arguments, **keywords)\n"
        "patched.read_document = interrupt_once\n"
        f"cancelled = {call}\n"
        "kept_cancel = signal.getsignal(signal.SIGINT) is handler\n"
        "patched.read_document = real\n"
        "os.kill(os.getpid(), signal.SIGINT)\n"
        "open(report, 'w').write(json.dumps({\n"
        "    'success': success, 'cancelled': cancelled,\n"
        "    'kept_success': kept_success, 'kept_cancel': kept_cancel,\n"
        "    'calls': calls,\n"
        "}))\n"
    )
    report = Path(tempfile.mkdtemp(prefix="wfv-handler-")) / "report.json"
    result = subprocess.run(
        [sys.executable, "-B", "-c", program, str(path), str(report)],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        timeout=30,
    )
    return report, result


def run_imported_launcher(prefix="", call="sdk_mcp_server.main()"):
    """Serve one initialized session through an imported `sdk_mcp_server.main`.

    The child registers an exit hook, answers `initialize`, then receives a real
    `SIGINT` with its input pipe still open. Only a callable that returns lets
    the hook run.
    """
    program = (
        "import atexit, os, sys\n"
        "from metaviewer_agents import sdk_mcp_server\n"
        f"{prefix}"
        "atexit.register(lambda: os.write(2, b'HOOK-RAN\\n'))\n"
        f"raise SystemExit({call})\n"
    )
    process = subprocess.Popen(
        [sys.executable, "-B", "-c", program],
        cwd=str(ROOT),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        process.stdin.write(mcp_frame(mcp_initialize()))
        process.stdin.flush()
        ready, _, _ = select.select([process.stdout], [], [], 8)
        if not ready:
            raise AssertionError("the imported launcher did not answer initialize")
        initialized = json.loads(process.stdout.readline())
        if initialized.get("id") != 1:
            raise AssertionError("the imported launcher answered another request")
        time.sleep(0.3)
        process.send_signal(signal.SIGINT)
        try:
            status = process.wait(timeout=8)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=10)
            raise AssertionError("the imported session did not return")
        output = process.stdout.read()
        error = process.stderr.read()
    finally:
        if process.poll() is None:
            process.kill()
            process.wait(timeout=10)
        for stream in (process.stdin, process.stdout, process.stderr):
            try:
                stream.close()
            except OSError:
                pass
    return subprocess.CompletedProcess(
        args=process.args, returncode=status, stdout=output, stderr=error
    ), initialized


def run_descriptor_recovery(prefix=""):
    """Close the descriptor under a real stream, silence it, then use the fd."""
    program = (
        "import io, os, sys\n"
        "from metaviewer_agents import workflow_validate as wv\n"
        f"{prefix}"
        "saved = os.dup(1)\n"
        "os.close(1)\n"
        "stream = io.TextIOWrapper(io.BufferedWriter(io.FileIO(saved, 'w', closefd=False)))\n"
        "os.close(saved)\n"
        "quieted = wv.silence_stream(stream)\n"
        "try:\n"
        "    os.write(saved, b'USABLE')\n"
        "    usable = True\n"
        "except OSError:\n"
        "    usable = False\n"
        "os.write(2, (str(quieted and usable) + chr(10)).encode())\n"
    )
    return subprocess.run(
        [sys.executable, "-B", "-c", program],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        timeout=30,
    )


class DeliveryWaitTests(unittest.TestCase):
    """A cancellation reaches the caller even while the output pipe is full.

    The r8 tip held `SIGINT` across the whole verdict write. With a full pipe
    the write never returned, so the cancel stayed pending until the caller
    drained it; the run then published a Revision and exited 0. The boundary
    now holds the signal only for a commit that cannot block - the push runs in
    non-blocking mode and reports a full outlet instead of parking - and polls
    the wait itself, so the cancel is answered while nothing has been written.
    """

    SIGNAL_GUARD = "        return signal.SIGINT in pending()\n"
    PUSH_GUARD = (
        "            if was_blocking:\n"
        "                os.set_blocking(descriptor, False)\n"
    )
    HIGH_OUTLET = 1050

    def setUp(self):
        self.directory = tempfile.mkdtemp(prefix="wfv-full-pipe-")
        self.path = write_document(self.directory, "valid", base_graph())

    def ready(self, name):
        return Path(self.directory) / (name + "-ready")

    def test_a_cancel_while_stdout_is_full_is_a_closed_refusal(self):
        ready = self.ready("shipped")
        program = _full_pipe_child(
            "wv",
            "mvctl.main(['workflow', 'validate', '--json-arg', "
            f"{str(self.path)!r}])",
            ready,
            prefix="from metaviewer_agents import mvctl, workflow_validate as wv\n",
        )
        result = run_full_stdout_case(program, ready)
        self.assertEqual(
            result.returncode,
            CANCELLED_STATUS,
            f"stdout={result.stdout[-200:]!r} stderr={result.stderr[-400:]!r}",
        )
        self.assertNotIn("Traceback", result.stderr)
        self.assertNotIn("KeyboardInterrupt", result.stderr)
        self.assertEqual(result.stderr.count("\n"), 1, result.stderr[-400:])
        assert_closed_record(self, result.stderr, "cancelled", CANCELLED_REASON)
        self.assertFalse(
            [line for line in result.stdout.splitlines() if line.lstrip().startswith("{")],
            "a verdict reached the caller",
        )

    def test_without_the_pending_poll_the_cancel_parks_in_the_wait(self):
        # Negative contrast: keep the wait and remove only the pending-signal
        # observation. Nothing can be written to the full pipe and the mask
        # stays held, so the run never learns about the cancel and is killed at
        # the watchdog bound. The writer thread the child used to start hid this
        # arm: the kernel delivered the signal to that thread, so the poll was
        # never consulted.
        ready = self.ready("no-poll")
        prefix = _private_module(
            "workflow_validate", "workflow_validate_without_poll",
            self.SIGNAL_GUARD, "        return False\n",
        )
        program = _full_pipe_child(
            "mutant",
            "mutant.run(['validate', '--json-arg', " f"{str(self.path)!r}])",
            ready,
            prefix=prefix,
        )
        result = run_full_stdout_case(program, ready, timeout=3)
        self.assertIsNone(
            result.returncode,
            "the mutant answered a cancel it cannot observe: "
            f"rc={result.returncode!r} stderr={result.stderr[-400:]!r}",
        )

    def test_a_full_outlet_above_the_select_bound_is_still_cancellable(self):
        # `select.select` refuses a descriptor at or above `FD_SETSIZE`, and a
        # caller reaches that by reopening its stdout higher up. The wait polls,
        # so it still observes the cancel; on the round base the same case never
        # answered one, because the failed wait read as "writable" and the run
        # parked in the masked write.
        previous = resource.getrlimit(resource.RLIMIT_NOFILE)
        self.addCleanup(resource.setrlimit, resource.RLIMIT_NOFILE, previous)
        resource.setrlimit(
            resource.RLIMIT_NOFILE, (max(previous[0], 4096), previous[1])
        )
        read_fd, write_fd = os.pipe()
        os.set_blocking(write_fd, False)
        while True:
            try:
                os.write(write_fd, b"#" * 4096)
            except BlockingIOError:
                break
        os.set_blocking(write_fd, True)
        os.dup2(write_fd, self.HIGH_OUTLET)
        os.close(write_fd)
        os.set_inheritable(self.HIGH_OUTLET, True)
        program = (
            "import io, os, sys\n"
            "from metaviewer_agents import mvctl\n"
            "sys.stdout = io.TextIOWrapper(\n"
            "    io.BufferedWriter(io.FileIO(int(sys.argv[2]), 'w', closefd=False)),\n"
            "    write_through=False,\n"
            ")\n"
            "raise SystemExit(\n"
            "    mvctl.main(['workflow', 'validate', '--json-arg', sys.argv[1]])\n"
            ")\n"
        )
        process = subprocess.Popen(
            [sys.executable, "-B", "-c", program, str(self.path), str(self.HIGH_OUTLET)],
            cwd=str(ROOT),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            pass_fds=(self.HIGH_OUTLET,),
            text=True,
        )
        os.close(self.HIGH_OUTLET)
        try:
            time.sleep(0.5)
            process.send_signal(signal.SIGINT)
            try:
                _, error = process.communicate(timeout=8)
                status = process.returncode
            except subprocess.TimeoutExpired:
                process.kill()
                _, error = process.communicate()
                status = None
        finally:
            if process.poll() is None:
                process.kill()
                process.wait(timeout=10)
            os.close(read_fd)
        self.assertEqual(
            status, CANCELLED_STATUS, f"the cancel was not answered: {error[-400:]!r}"
        )
        assert_closed_record(self, error, "cancelled", CANCELLED_REASON)

    def test_a_cancel_after_readiness_with_nothing_writable_is_a_refusal(self):
        # Readiness is reported and the outlet cannot take the record anyway,
        # which is the handoff the r9 probe measured. The commit runs under the
        # held mask and cannot block there, so the pending cancel is answered
        # instead of waiting for a write that cannot finish.
        ready = self.ready("commit-window")
        program = _full_pipe_child(
            "wv",
            "mvctl.main(['workflow', 'validate', '--json-arg', "
            f"{str(self.path)!r}], owns_streams=True)",
            ready,
            prefix=(
                "from metaviewer_agents import mvctl, workflow_validate as wv\n"
                "wv._await_writable = lambda *args: True\n"
            ),
        )
        result = run_full_stdout_case(program, ready, timeout=8)
        self.assertEqual(
            result.returncode,
            CANCELLED_STATUS,
            f"stdout={result.stdout[-200:]!r} stderr={result.stderr[-400:]!r}",
        )
        self.assertNotIn("Traceback", result.stderr)
        self.assertEqual(result.stderr.count("\n"), 1, result.stderr[-400:])
        assert_closed_record(self, result.stderr, "cancelled", CANCELLED_REASON)
        self.assertFalse(
            [line for line in result.stdout.splitlines() if line.lstrip().startswith("{")],
            "a verdict reached the caller",
        )

    def test_without_the_nonblocking_commit_the_cancel_parks_in_the_write(self):
        # Negative contrast: let the commit block again and change nothing else.
        # The same readiness report is followed by a blocking write, so the held
        # mask parks the run and the cancel stays pending until the caller
        # drains - exactly the r9 measurement: no record, no verdict, killed at
        # the watchdog bound.
        ready = self.ready("mutant")
        prefix = _private_module(
            "workflow_validate", "workflow_validate_blocking_commit",
            self.PUSH_GUARD, "            if was_blocking:\n                pass\n",
        )
        prefix += "mutant._await_writable = lambda *args: True\n"
        program = _full_pipe_child(
            "mutant",
            "mutant.run(['validate', '--json-arg', "
            f"{str(self.path)!r}], owns_streams=True)",
            ready,
            prefix=prefix,
        )
        result = run_full_stdout_case(program, ready, timeout=3)
        self.assertIsNone(
            result.returncode,
            "the mutant answered a cancel it should not have reached: "
            f"rc={result.returncode!r} stderr={result.stderr[-400:]!r}",
        )


class HandlerOwnershipTests(unittest.TestCase):
    """An imported caller keeps its own `SIGINT` disposition.

    The r8 tip installed the boundary handler without restoring the caller's.
    A host that calls `mvctl.main()` lost its handler for the rest of its life,
    and a cancelled call could leave it ignoring `SIGINT` altogether.
    """

    RESTORE_GUARD = (
        "    finally:\n"
        "        _restore_cancel_handler(\n"
        "            previous, owns_streams and (quiet_teardown or cancellation.requested)\n"
        "        )\n"
    )

    def setUp(self):
        self.directory = tempfile.mkdtemp(prefix="wfv-handler-")
        self.path = write_document(self.directory, "valid", base_graph())

    def report(self, prefix, call=None):
        report, result = run_inprocess_handler_case(self.path, prefix, call)
        self.assertEqual(result.returncode, 0, result.stderr[-400:])
        return json.loads(report.read_text())

    def test_the_caller_keeps_its_handler_after_success_and_cancellation(self):
        observed = self.report("runner = mvctl\npatched = wv\n")
        self.assertEqual(observed["success"], wv.EXIT_OK)
        self.assertEqual(observed["cancelled"], CANCELLED_STATUS)
        self.assertTrue(observed["kept_success"], observed)
        self.assertTrue(observed["kept_cancel"], observed)
        self.assertEqual(observed["calls"], [int(signal.SIGINT)], observed)

    def test_without_the_restore_the_caller_loses_its_handler(self):
        # Negative contrast: replace only the restore with no call at all, so
        # the one variable is whether the disposition comes back. The caller's
        # handler is gone after the first call, so the third signal neither
        # runs it nor proves the disposition came back.
        prefix = _private_module(
            "workflow_validate", "workflow_validate_without_restore",
            self.RESTORE_GUARD, "    finally:\n        pass\n",
        )
        prefix += (
            "runner = sys.modules['workflow_validate_without_restore']\n"
            "patched = runner\n"
        )
        observed = self.report(
            prefix, "runner.run(['validate', '--json-arg', valid])"
        )
        self.assertEqual(observed["success"], wv.EXIT_OK)
        self.assertEqual(observed["cancelled"], CANCELLED_STATUS)
        self.assertFalse(observed["kept_success"], observed)
        self.assertFalse(observed["kept_cancel"], observed)
        self.assertEqual(observed["calls"], [], observed)


class UnexpectedDeliveryTests(unittest.TestCase):
    """An unanticipated delivery failure is one closed record, never a trace.

    `reply_valid`/`reply_refused` and `_deliver` used to run after the last
    `except Exception` in the boundary, so a stream whose `write` raised a
    family the I/O handlers do not name escaped as exit 1 with a traceback.
    """

    DELIVERY_GUARD = (
        "    except Exception:\n"
        "        # The stream that failed while delivering the verdict is retired by the\n"
        "        # returning boundary, so the interpreter's shutdown flush cannot raise\n"
        "        # over the record the caller is about to receive.\n"
        '        _usage_refusal("internal_error", "validation could not complete", owns_streams)\n'
        "        return EXIT_USAGE\n"
    )

    def setUp(self):
        self.directory = tempfile.mkdtemp(prefix="wfv-deliver-error-")
        self.path = write_document(self.directory, "valid", base_graph())

    def test_an_unexpected_delivery_failure_is_a_closed_refusal(self):
        result = run_cli_with_unexpected_delivery_failure(self.path)
        self.assertEqual(result.returncode, wv.EXIT_USAGE, result.stderr[-400:])
        self.assertEqual(result.stdout, "")
        assert_closed_record(
            self, result.stderr, "internal_error", "validation could not complete"
        )

    def test_without_the_guard_the_failure_escapes(self):
        mutant = mutated_module(
            "workflow_validate_without_delivery_guard",
            self.DELIVERY_GUARD,
            "    except ValueError:\n        return EXIT_USAGE\n",
        )
        self.addCleanup(sys.modules.pop, mutant.__name__, None)

        class Broken:
            def write(self, payload):
                raise RuntimeError("injected delivery failure")

            def flush(self):
                raise RuntimeError("injected delivery failure")

        original = sys.stdout
        sys.stdout = Broken()
        try:
            with self.assertRaises(RuntimeError):
                mutant.run(["validate", "--json-arg", str(self.path)])
            # Control: the shipped module answers the same stream with its
            # closed record, so the difference is the guard alone. The boundary
            # retires a stream it cannot flush on the way out, so the control
            # gets a fresh one rather than the retired stream.
            sys.stdout = Broken()
            with contextlib.redirect_stderr(io.StringIO()) as record:
                self.assertEqual(
                    wv.run(["validate", "--json-arg", str(self.path)]), wv.EXIT_USAGE
                )
        finally:
            sys.stdout = original
        self.assertEqual(
            json.loads(record.getvalue())["code"], "internal_error"
        )


class ImportedLauncherTests(unittest.TestCase):
    """`sdk_mcp_server.main()` returns to an importing host, hooks included.

    The r8 tip ended the whole process with `os._exit`, so an imported caller
    never regained control and its exit hooks never ran. Only the standalone
    `__main__` launcher leaves through the OS now.
    """

    MAIN_GUARD = (
        "    except KeyboardInterrupt:\n"
        "        _ignore_sigint()\n"
        "        return EXIT_INTERRUPTED\n"
    )

    def test_an_imported_caller_regains_control_and_runs_its_hooks(self):
        result, initialized = run_imported_launcher()
        self.assertEqual(result.returncode, CANCELLED_STATUS, result.stderr[-400:])
        self.assertIn("HOOK-RAN", result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertEqual(
            initialized["result"]["serverInfo"]["name"], sdk_mcp_server.SERVER_NAME
        )
        self.assertEqual(
            sdk_mcp_server.create_server().name, sdk_mcp_server.SERVER_NAME
        )

    def test_without_the_return_the_host_never_runs_its_hook(self):
        # Negative contrast: put the forced exit back inside the callable, and
        # change nothing else. The status is still 130, but the imported host's
        # hook cannot run.
        prefix = _private_module(
            "sdk_mcp_server", "sdk_mcp_server_forced_exit", self.MAIN_GUARD,
            "    except KeyboardInterrupt:\n"
            "        _ignore_sigint()\n"
            "        os._exit(EXIT_INTERRUPTED)\n",
        )
        result, _initialized = run_imported_launcher(
            prefix=prefix, call="mutant.main()"
        )
        self.assertEqual(result.returncode, CANCELLED_STATUS, result.stderr[-400:])
        self.assertNotIn("HOOK-RAN", result.stderr)


class DescriptorRecoveryTests(unittest.TestCase):
    """Silencing a stream leaves its descriptor usable, not dangling.

    A verdict stream whose descriptor the caller closed has to be redirected
    before the interpreter flushes it again; without that, the shutdown flush
    raises `EBADF` over the record the caller already has (exit 120).
    """

    DUP2_GUARD = (
        "            os.dup2(null_fd, descriptor)\n"
        "            quieted = True\n"
    )

    def test_silencing_a_closed_descriptor_keeps_it_writable(self):
        result = run_descriptor_recovery()
        self.assertEqual(result.stdout, "")
        self.assertEqual(result.stderr.strip(), "True", result.stderr[-400:])

    def test_without_the_redirection_the_descriptor_stays_closed(self):
        # Negative contrast: replace only the `dup2` and its success marker.
        prefix = _private_module(
            "workflow_validate", "workflow_validate_without_dup2",
            self.DUP2_GUARD, "            quieted = False\n",
        )
        prefix += (
            "import sys as _sys\n"
            "wv = _sys.modules['workflow_validate_without_dup2']\n"
        )
        result = run_descriptor_recovery(prefix=prefix)
        self.assertEqual(result.stderr.strip(), "False", result.stderr[-400:])

    def run_collision_probe(self, prefix="", module="wv"):
        program = prefix + (
            "import errno, io, os, stat, sys\n"
            "from metaviewer_agents import workflow_validate as wv\n"
            "descriptor = os.dup(1)\n"
            "with io.FileIO(descriptor, 'wb', closefd=False) as stream:\n"
            "    os.close(descriptor)\n"
            f"    assert {module}.silence_stream(stream)\n"
            "    try:\n"
            "        assert os.write(descriptor, b'x') == 1\n"
            "        assert stat.S_ISCHR(os.fstat(descriptor).st_mode)\n"
            "    except OSError as error:\n"
            "        assert error.errno == errno.EBADF\n"
            "        print('closed')\n"
            "    else:\n"
            "        os.close(descriptor)\n"
            "        print('writable')\n"
        )
        return subprocess.run(
            [sys.executable, "-B", "-c", program], cwd=ROOT, timeout=5,
            capture_output=True, text=True, check=True,
        )

    def test_the_null_device_reuses_the_stream_descriptor_and_keeps_it_writable(self):
        result = self.run_collision_probe()
        self.assertEqual((result.stdout, result.stderr), ("writable\n", ""))

    def test_without_the_collision_guard_the_descriptor_is_closed(self):
        prefix = _private_module(
            "workflow_validate", "workflow_validate_without_collision_guard",
            "            if null_fd != descriptor:\n", "            if True:\n",
        )
        result = self.run_collision_probe(prefix, "mutant")
        self.assertEqual((result.stdout, result.stderr), ("closed\n", ""))

    def test_silencing_an_open_outlet_does_not_leak_the_null_device_descriptor(self):
        with open(os.devnull, "wb", buffering=0) as stream:
            before = len(os.listdir("/proc/self/fd"))
            for _ in range(16):
                self.assertTrue(wv.silence_stream(stream))
            self.assertEqual(len(os.listdir("/proc/self/fd")), before)


class NestedOrderingTests(unittest.TestCase):
    """Nested diagnostics order by their whole path, ancestors included.

    A sort key built from the leaf segment alone reverses two defects whose
    ancestors order one way and whose leaves order the other.
    """

    SCHEMA = {
        "type": "object",
        "properties": {
            "zulu": {
                "type": "object",
                "properties": {"alpha": {"type": "string"}},
            },
            "alpha": {
                "type": "object",
                "properties": {"zulu": {"type": "string"}},
            },
        },
    }
    INSTANCE = {"zulu": {"alpha": 1}, "alpha": {"zulu": 2}}
    SORT_KEY = "    return (_segments_of(error.path), error.keyword, error.detail)"

    def paths(self, module):
        return [error.path for error in module.SchemaValidator(self.SCHEMA).errors(self.INSTANCE)]

    def test_the_ancestor_decides_the_order(self):
        self.assertEqual(self.paths(wv), ["/alpha/zulu", "/zulu/alpha"])

    def test_without_the_ancestor_the_order_reverses(self):
        mutant = mutated_module(
            "workflow_validate_without_ancestor_order",
            self.SORT_KEY,
            "    return (_segments_of(error.path)[-1:], error.keyword, error.detail)",
        )
        self.addCleanup(sys.modules.pop, mutant.__name__, None)
        self.assertEqual(self.paths(mutant), ["/zulu/alpha", "/alpha/zulu"])


class SamePointerOrderTests(unittest.TestCase):
    EXPECTED = [("/nodes/6", "approval-correlation"), ("/nodes/6", "checkpoint-start")]

    def at_checkpoint(self, module):
        errors, _ = module.validate_document(crafted_checkpoint_start())
        return [(error.path, error.keyword) for error in errors if error.path == "/nodes/6"]

    def test_two_graph_defects_at_one_pointer_order_by_keyword(self):
        self.assertEqual(self.at_checkpoint(wv), self.EXPECTED)

    def test_the_cli_reason_keeps_the_canonical_first_defects(self):
        with tempfile.TemporaryDirectory(prefix="wfv-order-") as directory:
            path = write_document(directory, "checkpoint", crafted_checkpoint_start())
            result = run_cli(directory, "--json-arg", str(path), timeout=5)
        self.assertEqual((result.returncode, result.stderr), (wv.EXIT_INVALID, ""))
        self.assertEqual(
            json.loads(result.stdout)["error"]["reason"],
            "document refused: 3 defect(s); first: /nodes/5 [approval-correlation]; "
            "/nodes/6 [approval-correlation]; /nodes/6 [checkpoint-start]",
        )

    def test_three_schema_defects_at_one_pointer_order_by_keyword(self):
        schema = {
            "properties": {"value": {
                "type": "string",
                "oneOf": [{"type": "integer"}, {"minimum": 0}],
                "const": None,
            }},
        }
        errors = wv.SchemaValidator(schema).errors({"value": 7})
        self.assertEqual(
            [(error.path, error.keyword) for error in errors],
            [("/value", "const"), ("/value", "oneOf"), ("/value", "type")],
        )

    def test_ignoring_the_keyword_leaves_defects_in_discovery_order(self):
        mutant = mutated_module(
            "workflow_validate_without_keyword_order", NestedOrderingTests.SORT_KEY,
            "    return (_segments_of(error.path),)",
        )
        self.addCleanup(sys.modules.pop, mutant.__name__, None)
        self.assertEqual(self.at_checkpoint(mutant), self.EXPECTED[::-1])

    def test_an_untyped_pointer_keeps_digit_names_and_decodes_escapes(self):
        path = wv._child("/inputs/10/a~1b~0c", "slot")
        self.assertEqual(path.segments, ((1, "inputs"), (1, "10"), (1, "a/b~c"), (1, "slot")))
        self.assertLess(wv._segments_of("/inputs/10"), wv._segments_of("/inputs/2"))


class RecoveryFieldContractTests(unittest.TestCase):
    """Every JSON-RPC error carries all three recovery fields.

    The launcher assertion compares the whole `data` object, so a producer that
    drops one field turns it red. Each private copy omits exactly one.
    """

    DATA = (
        "            \"data\": {\n"
        "                \"reason\": reason,\n"
        "                \"retry_after\": None,\n"
        "                \"next_command\": None,\n"
        "            },\n"
    )

    def mutant(self, name, replacement):
        module = mutated_module(
            name, self.DATA, replacement, source_file=sdk_mcp_server.__file__
        )
        self.addCleanup(sys.modules.pop, module.__name__, None)
        return module

    def test_the_shipped_error_carries_the_closed_data_object(self):
        error = sdk_mcp_server._error(None, -32602, "Invalid params", "fixed")["error"]
        self.assertEqual(
            error["data"],
            {"reason": "fixed", "retry_after": None, "next_command": None},
        )

    def test_each_omitted_field_would_fail_the_launcher_assertion(self):
        fields = ("reason", "retry_after", "next_command")
        for omitted in fields:
            kept = [
                line
                for line in self.DATA.splitlines(keepends=True)
                if ('"%s":' % omitted) not in line
            ]
            replacement = "".join(kept)
            with self.subTest(omitted=omitted):
                module = self.mutant(
                    "sdk_mcp_server_without_" + omitted, replacement
                )
                error = module._error(None, -32602, "Invalid params", "fixed")["error"]
                self.assertNotIn(omitted, error["data"])
                # The shipped assertion names the exact closed shape, so this
                # object cannot pass it.
                self.assertNotEqual(
                    error["data"],
                    {"reason": "fixed", "retry_after": None, "next_command": None},
                )


def boundary_record(payload):
    """The one closed record in a stderr transcript, or None."""
    for line in payload.splitlines():
        if line.startswith("{"):
            return json.loads(line)
    return None


DOUBLE_CANCEL_PROGRAM = (
    "import atexit, os, sys, time\n"
    "from metaviewer_agents import mvctl, workflow_validate as wv\n"
    # A teardown the caller can observe, like a real interpreter shutdown: the
    # repeated cancel has to land after the boundary has returned and before the
    # process is gone, which is the window the restore used to re-arm.
    "def teardown():\n"
    "    os.write(2, b'TEARDOWN\\n')\n"
    "    time.sleep(0.2)\n"
    "atexit.register(teardown)\n"
    "real = wv.read_document\n"
    "def slow(path):\n"
    "    os.write(2, b'IN-READ\\n')\n"
    "    time.sleep(0.05)\n"
    "    return real(path)\n"
    "wv.read_document = slow\n"
    "raise SystemExit(mvctl.main(['workflow', 'validate', '--json-arg', sys.argv[1]],"
    " owns_streams=True))\n"
)


class RepeatedCancelTests(unittest.TestCase):
    """A second `SIGINT` after the cancelled record cannot kill the process.

    The `cancel` handler ignores `SIGINT` before it raises, and that is what
    keeps the teardown of a cancelled run quiet. Restoring the caller's default
    disposition on the cancellation path re-armed it just in time for a repeated
    cancel: the run died by signal and printed a raw `KeyboardInterrupt` beside a
    record that already said it had ended.
    """

    def setUp(self):
        self.directory = tempfile.mkdtemp(prefix="wfv-repeat-cancel-")
        self.path = write_document(self.directory, "valid", base_graph())

    def run_once(self):
        process = subprocess.Popen(
            [sys.executable, "-B", "-c", DOUBLE_CANCEL_PROGRAM, str(self.path)],
            cwd=str(ROOT),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        try:
            self.assertIn("IN-READ", process.stderr.readline())
            process.send_signal(signal.SIGINT)
            record = process.stderr.readline()
            self.assertTrue(record.startswith("{"), record)
            # The record is out; the boundary returns and teardown begins. The
            # repeated cancel belongs to that window, not to the refusal write.
            self.assertIn("TEARDOWN", process.stderr.readline())
            process.send_signal(signal.SIGINT)
            status = process.wait(timeout=15)
            rest = process.stderr.read()
        finally:
            if process.poll() is None:
                process.kill()
                process.wait(timeout=10)
            for stream in (process.stdout, process.stderr):
                stream.close()
        return status, record, rest

    def test_a_repeated_cancel_leaves_the_cancelled_status(self):
        for attempt in range(5):
            with self.subTest(attempt=attempt):
                status, record, rest = self.run_once()
                payload = record + rest
                self.assertEqual(
                    status,
                    CANCELLED_STATUS,
                    f"the process did not leave with the cancelled status: "
                    f"rc={status!r} stderr={payload[-400:]!r}",
                )
                self.assertNotIn("Traceback", payload)
                self.assertNotIn("KeyboardInterrupt", payload)
                assert_closed_record(self, record, "cancelled", CANCELLED_REASON)
                # Nothing may follow the teardown marker: a second record or an
                # interpreter trace would ride along here.
                self.assertEqual(rest.strip(), "", payload[-400:])


class InstallWindowTests(unittest.TestCase):
    """A `SIGINT` that lands while the handler is installed is still answered.

    Installing the disposition outside the guarded region left one eval-breaker
    window uncovered: the handler had already ignored the signal, the record was
    never written, and the raw `KeyboardInterrupt` escaped the boundary.
    """

    PROGRAM = (
        "import os, signal, sys\n"
        "from metaviewer_agents import workflow_validate as wv\n"
        "real = signal.signal\n"
        "armed = []\n"
        "def patched(signum, handler):\n"
        "    previous = real(signum, handler)\n"
        "    if not armed and signum == signal.SIGINT and handler is not signal.SIG_IGN:\n"
        "        armed.append(True)\n"
        "        os.kill(os.getpid(), signal.SIGINT)\n"
        "    return previous\n"
        "signal.signal = patched\n"
        "status = wv.run(['validate', '--json-arg', sys.argv[1]], owns_streams=True)\n"
        "os.write(2, b'STATUS %d\\n' % status)\n"
        "signal.signal = real\n"
        "os.kill(os.getpid(), signal.SIGINT)\n"
        "os.write(2, b'SURVIVED\\n')\n"
    )

    def test_a_signal_during_the_install_is_a_closed_cancellation(self):
        directory = tempfile.mkdtemp(prefix="wfv-install-window-")
        path = write_document(directory, "valid", base_graph())
        result = subprocess.run(
            [sys.executable, "-B", "-c", self.PROGRAM, str(path)],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(result.returncode, 0, result.stderr[-400:])
        self.assertNotIn("Traceback", result.stderr)
        record = boundary_record(result.stderr)
        self.assertIsNotNone(record, result.stderr[-400:])
        self.assertEqual(record["code"], "cancelled")
        self.assertIsNone(record["retry_after"])
        self.assertIsNone(record["next_command"])
        self.assertIn("STATUS 130", result.stderr)
        # A second cancel during the return is ignored, as on every cancel path.
        self.assertIn("SURVIVED", result.stderr)


class LauncherCallerStateTests(unittest.TestCase):
    """An imported `sdk_mcp_server.main()` gives the host back its own process.

    `_ignore_sigint` is a process-wide change, and the frame reader waits on a
    descriptor the host still owns. Returning 130 without undoing either left the
    host unable to interrupt itself and let the abandoned reader swallow the next
    frame the host wrote to its own stdin.
    """

    PROGRAM = (
        "import json, os, select, signal, sys, threading\n"
        "from metaviewer_agents import sdk_mcp_server\n"
        "before = signal.getsignal(signal.SIGINT)\n"
        "status = sdk_mcp_server.main()\n"
        "after = signal.getsignal(signal.SIGINT)\n"
        "state = {\n"
        "    'status': status,\n"
        "    'before_default': before is signal.default_int_handler,\n"
        "    'restored': after is signal.default_int_handler,\n"
        "    'live': [thread.name for thread in threading.enumerate()],\n"
        "}\n"
        "os.write(2, b'STATE ' + json.dumps(state).encode() + b'\\n')\n"
        "os.write(2, b'HOST-WINDOW\\n')\n"
        "ready, _, _ = select.select([0], [], [], 5.0)\n"
        "os.write(2, b'HOST-READ ' + (os.read(0, 4096) if ready else b'NONE') + b'\\n')\n"
    )

    FRAME = b'{"jsonrpc":"2.0","id":7,"method":"ping","params":{}}\n'

    def test_the_host_keeps_its_signal_and_its_stdin(self):
        process = subprocess.Popen(
            [sys.executable, "-B", "-c", self.PROGRAM],
            cwd=str(ROOT),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        try:
            process.stdin.write(mcp_frame(mcp_initialize()).encode("utf-8"))
            process.stdin.flush()
            ready, _, _ = select.select([process.stdout], [], [], 10)
            self.assertTrue(ready, "the imported launcher did not answer initialize")
            self.assertEqual(json.loads(process.stdout.readline())["id"], 1)
            time.sleep(0.3)
            process.send_signal(signal.SIGINT)
            lines, state = [], None
            deadline = time.time() + 15
            while time.time() < deadline:
                raw = process.stderr.readline()
                if not raw:
                    break
                line = raw.decode("utf-8", "replace")
                lines.append(line)
                if line.startswith("STATE "):
                    state = json.loads(line[6:])
                elif line.startswith("HOST-WINDOW"):
                    # The host's own frame, written once the call has returned.
                    process.stdin.write(self.FRAME)
                    process.stdin.flush()
                elif line.startswith("HOST-READ"):
                    break
            transcript = "".join(lines)
        finally:
            if process.poll() is None:
                process.kill()
            process.wait(timeout=15)
            for stream in (process.stdin, process.stdout, process.stderr):
                try:
                    stream.close()
                except OSError:
                    pass
        self.assertIsNotNone(state, transcript[-400:])
        self.assertTrue(state["before_default"], state)
        self.assertEqual(state["status"], sdk_mcp_server.EXIT_INTERRUPTED, state)
        self.assertTrue(
            state["restored"],
            "the host's SIGINT disposition did not come back: %r" % (state,),
        )
        self.assertNotIn("mcp-stdin", state["live"], state["live"])
        self.assertIn("HOST-READ " + self.FRAME.decode(), transcript)


class HostWriteTests(unittest.TestCase):
    class Outlet:
        def __init__(self, count):
            self.count = count
            self.flushed = False

        def write(self, payload):
            return self.count

        def flush(self):
            self.flushed = True

    def test_a_short_host_write_is_not_delivery(self):
        for count in (3, None):
            with self.subTest(count=count):
                outlet = self.Outlet(count)
                self.assertFalse(wv.write_and_flush(outlet, b"response"))
                self.assertFalse(outlet.flushed)
        outlet = self.Outlet(8)
        self.assertTrue(wv.write_and_flush(outlet, b"response"))
        self.assertTrue(outlet.flushed)

    def test_a_descriptor_less_frame_that_short_writes_is_a_transport_failure(self):
        for count, delivered in ((3, False), (8, True)):
            with self.subTest(count=count):
                outlet = self.Outlet(count)
                self.assertEqual(asyncio.run(
                    sdk_mcp_server._write_frame(outlet, None, b"response")
                ), delivered)

    def test_a_partial_record_is_not_committed(self):
        outlet = self.Outlet(3)
        delivered = []
        with contextlib.redirect_stdout(outlet):
            status = wv._deliver({"ok": True}, wv.EXIT_OK, delivered, False,
                                 wv._Cancellation())
        self.assertIsNone(status)
        self.assertEqual(delivered, [])


class RefusalStreamTests(unittest.TestCase):
    """Every refusal path leaves the documented status, never a trace.

    Only the delivery guard retired a stdout it could not redirect. A refusal
    writes to stderr, so the descriptor was never touched, and the interpreter's
    shutdown flush of that same stream printed an `Exception ignored` trace and
    turned the documented status into 120.
    """

    STUB = (
        "class Broken:\n"
        "    def write(self, payload):\n"
        "        raise RuntimeError('injected flush failure')\n"
        "    def flush(self):\n"
        "        raise RuntimeError('injected flush failure')\n"
    )

    def setUp(self):
        self.directory = self.enterContext(tempfile.TemporaryDirectory(prefix="wfv-refusal-stream-"))
        self.path = write_document(self.directory, "valid", base_graph())

    def run_child(self, body, arguments=()):
        return subprocess.run(
            [sys.executable, "-B", "-c", self.STUB + body, *arguments],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            timeout=30,
            stdin=subprocess.DEVNULL,
        )

    def test_a_usage_refusal_keeps_its_status_without_a_trace(self):
        result = self.run_child(
            "import sys\n"
            "from metaviewer_agents import mvctl\n"
            "sys.stdout = Broken()\n"
            "raise SystemExit(mvctl.main(['workflow', 'validate'], owns_streams=True))\n"
        )
        self.assertEqual(result.returncode, wv.EXIT_USAGE, result.stderr[-400:])
        assert_closed_record(self, result.stderr, "usage_error", "invalid command line")

    def test_an_input_refusal_keeps_its_status_without_a_trace(self):
        result = self.run_child(
            "import sys\n"
            "from metaviewer_agents import mvctl\n"
            "sys.stdout = Broken()\n"
            "raise SystemExit(mvctl.main("
            "['workflow', 'validate', '--json-arg', '/nonexistent/graph.json'],"
            " owns_streams=True))\n"
        )
        self.assertEqual(result.returncode, wv.EXIT_USAGE, result.stderr[-400:])
        assert_closed_record(self, result.stderr, "input_error", "invalid input file")

    def test_a_full_refusal_outlet_preserves_the_failure_status(self):
        program = (
            "import io, os, sys\n"
            "from metaviewer_agents import mvctl\n"
            "class Outlet:\n"
            "    raw = io.FileIO(2, 'w', closefd=False)\n"
            "    write = raw.write\n"
            "    def flush(self): os.write(1, b'flush attempted')\n"
            "os.set_blocking(2, False)\n"
            "os.write(2, b'x' * 4096)\n"
            "sys.stderr = Outlet()\n"
            "try:\n"
            "    status = mvctl.main(['workflow', 'validate'])\n"
            "finally:\n"
            "    sys.stderr = sys.__stderr__\n"
            "raise SystemExit(status)\n"
        )
        with subprocess.Popen(
            [sys.executable, "-B", "-c", program], cwd=ROOT, stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, pipesize=4096,
        ) as process:
            try:
                # Leave stderr full until the refusal has tried to write.
                self.assertEqual(process.wait(timeout=5), wv.EXIT_USAGE)
                output, error = process.communicate(timeout=5)
            finally:
                if process.poll() is None:
                    process.kill()
                    process.wait(timeout=5)
        self.assertEqual(output, b"")
        self.assertEqual(error, b"x" * 4096)

    def test_help_with_stdout_closed_is_a_typed_transport_failure(self):
        result = run_with_closed_descriptor(
            [sys.executable, "-B", "-m", "metaviewer_agents.mvctl",
             "workflow", "validate", "--help"], 1,
        )
        self.assertEqual(result.returncode, wv.EXIT_USAGE)
        self.assertEqual(result.stdout, "")
        assert_closed_record(self, result.stderr, "internal_error", UNDELIVERABLE_REASON)

    def test_a_cancelled_run_keeps_its_status_without_a_trace(self):
        result = self.run_child(
            "import os, sys\n"
            "from metaviewer_agents import mvctl, workflow_validate as module\n"
            "real = module.read_document\n"
            "def interrupt(*arguments, **keywords):\n"
            "    os.kill(os.getpid(), 2)\n"
            "    return real(*arguments, **keywords)\n"
            "module.read_document = interrupt\n"
            "sys.stdout = Broken()\n"
            "raise SystemExit(mvctl.main("
            "['workflow', 'validate', '--json-arg', sys.argv[1]], owns_streams=True))\n",
            arguments=(str(self.path),),
        )
        self.assertEqual(result.returncode, CANCELLED_STATUS, result.stderr[-400:])
        assert_closed_record(self, result.stderr, "cancelled", CANCELLED_REASON)

    def test_a_launcher_exception_keeps_its_status_without_a_trace(self):
        result = self.run_child(
            "import sys\n"
            "from metaviewer_agents import sdk_mcp_server\n"
            "sys.stdout = Broken()\n"
            "raise SystemExit(sdk_mcp_server._serve(restore_disposition=False))\n"
        )
        self.assertEqual(
            result.returncode, sdk_mcp_server.EXIT_WRITE_FAILED, result.stderr[-400:]
        )
        self.assertNotIn("Traceback", result.stderr)
        self.assertNotIn("Exception ignored", result.stderr)
        self.assertEqual(result.stderr, "")

    def test_a_healthy_stdout_is_left_in_place(self):
        # The retiring probe must not redirect a stream the caller can still use:
        # dup2 over a working descriptor would discard the host's own output.
        # The identity is read inside the redirection, while it is still
        # installed, so a retirement that assigns a different `sys.stdout` shows
        # up here instead of after a restore that would hide it. The real
        # descriptor under backpressure is covered by `CallerOutputStreamTests`.
        original = sys.stdout
        delivered = io.StringIO()
        try:
            with contextlib.redirect_stdout(delivered):
                self.assertEqual(
                    wv.run(["validate", "--json-arg", str(self.path)]), wv.EXIT_OK
                )
                self.assertIs(sys.stdout, delivered)
        finally:
            self.assertIs(sys.stdout, original)
        self.assertEqual(json.loads(delivered.getvalue())["ok"], True)


class DeliveryHandoffTests(unittest.TestCase):
    """A cancel that lands after readiness and before the first verdict byte.

    The r9 probe delivered a real `SIGINT` once the descriptor polled writable
    and before the first byte was written: the run published a Revision and
    exited 0, so a cancellation the caller asked for was answered with a
    verdict. `_deliver` rechecks the pending signal under the mask it already
    holds for the commit, so that handoff decides the run.
    """

    RECHECK_GUARD = (
        "        if not self.offset and cancelled():\n"
        "            raise KeyboardInterrupt\n"
    )
    WAIT = (
        "real = {module}._await_writable\n"
        "sent = []\n"
        "def wait_then_signal(*args):\n"
        "    ready = real(*args)\n"
        "    if ready and not sent:\n"
        "        sent.append(True)\n"
        "        os.kill(os.getpid(), signal.SIGINT)\n"
        "    return ready\n"
        "{module}._await_writable = wait_then_signal\n"
    )

    def setUp(self):
        self.directory = self.enterContext(tempfile.TemporaryDirectory(prefix="wfv-handoff-"))
        self.path = write_document(self.directory, "valid", base_graph())

    def run_child(self, program):
        return subprocess.run(
            [sys.executable, "-B", "-c", program, str(self.path)],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            timeout=30,
        )

    def test_a_cancel_between_readiness_and_the_first_byte_is_a_refusal(self):
        program = (
            "import os, signal, sys\n"
            "from metaviewer_agents import mvctl, workflow_validate as wv\n"
            + self.WAIT.format(module="wv")
            + "raise SystemExit(\n"
            "    mvctl.main(['workflow', 'validate', '--json-arg', sys.argv[1]])\n"
            ")\n"
        )
        result = self.run_child(program)
        self.assertEqual(
            result.returncode,
            CANCELLED_STATUS,
            f"stdout={result.stdout[-200:]!r} stderr={result.stderr[-400:]!r}",
        )
        self.assertEqual(result.stdout, "", "a verdict reached the caller")
        assert_closed_record(self, result.stderr, "cancelled", CANCELLED_REASON)

    def test_without_the_recheck_the_handoff_publishes_the_verdict(self):
        # Negative contrast: remove only the post-readiness recheck. The cancel
        # is already pending when the commit starts, so the run writes the
        # Revision, commits the status and reports it - the r9 measurement.
        prefix = _private_module(
            "workflow_validate", "workflow_validate_without_handoff_check",
            self.RECHECK_GUARD, "        pass\n",
        )
        program = (
            "import os, signal, sys\n"
            + prefix
            + "mutant = sys.modules['workflow_validate_without_handoff_check']\n"
            + self.WAIT.format(module="mutant")
            + "raise SystemExit(\n"
            "    mutant.run(['validate', '--json-arg', sys.argv[1]])\n"
            ")\n"
        )
        result = self.run_child(program)
        self.assertEqual(
            result.returncode,
            wv.EXIT_OK,
            f"stdout={result.stdout[-200:]!r} stderr={result.stderr[-400:]!r}",
        )
        self.assertEqual(result.stderr, "")
        self.assertTrue(json.loads(result.stdout)["ok"])

    def interrupt_short_write(self, close_reader=False):
        graph = base_graph()
        graph["workflow_id"] = "w" * 24_576
        path = write_document(self.directory, "large-revision", graph)
        command = [
            sys.executable, "-B", "-m", "metaviewer_agents.mvctl",
            "workflow", "validate", "--json-arg", str(path),
        ]
        with subprocess.Popen(
            command, cwd=ROOT, stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, pipesize=4096,
        ) as process:
            try:
                # The Revision exceeds the pipe capacity. Readiness on the read
                # end proves a short write occurred without freeing any space.
                self.assertTrue(select.select([process.stdout], [], [], 5)[0])
                process.send_signal(signal.SIGINT)
                if close_reader:
                    process.stdout.close()
                    process.wait(timeout=5)
                    return process.returncode, b"", process.stderr.read(4096)
                output, error = process.communicate(timeout=5)
                return process.returncode, output, error
            finally:
                if process.poll() is None:
                    process.kill()
                    process.wait(timeout=5)

    def test_sigint_after_the_first_short_write_finishes_the_revision(self):
        status, output, error = self.interrupt_short_write()
        self.assertEqual(status, 0, (len(output), error))
        self.assertEqual(error, b"")
        self.assertEqual(output.count(b"\n"), 1)
        revision = json.loads(output)
        self.assertTrue(revision["ok"])
        self.assertEqual(revision["result"]["workflow_id"], "w" * 24_576)

    def test_a_transport_failure_after_the_first_short_write_is_not_cancelled(self):
        status, _, error = self.interrupt_short_write(close_reader=True)
        self.assertEqual(status, wv.EXIT_USAGE, error)
        assert_closed_record(self, error.decode(), "internal_error", UNDELIVERABLE_REASON)

    def test_sigint_during_the_caller_flush_cancels_before_the_first_byte(self):
        result = self.run_child(
            "import os, signal, sys\n"
            "from metaviewer_agents import mvctl\n"
            "class Outlet:\n"
            "    stream = sys.stdout\n"
            "    fileno = stream.fileno\n"
            "    write = stream.write\n"
            "    first = True\n"
            "    def flush(self):\n"
            "        if self.first:\n"
            "            self.first = False\n"
            "            os.kill(os.getpid(), signal.SIGINT)\n"
            "        self.stream.flush()\n"
            "sys.stdout = Outlet()\n"
            "status = mvctl.main(['workflow', 'validate', '--json-arg', sys.argv[1]])\n"
            "assert signal.getsignal(signal.SIGINT) is signal.default_int_handler\n"
            "raise SystemExit(status)\n"
        )
        self.assertEqual(result.returncode, CANCELLED_STATUS, result.stderr)
        self.assertEqual(result.stdout, "")
        assert_closed_record(self, result.stderr, "cancelled", CANCELLED_REASON)

    def test_imported_delivery_flushes_the_host_prefix_before_the_verdict(self):
        result = self.run_child(
            "import json, os, sys\n"
            "from metaviewer_agents import mvctl\n"
            "class Outlet:\n"
            "    stream = sys.stdout\n"
            "    fileno = stream.fileno\n"
            "    flush = stream.flush\n"
            "    writes = []\n"
            "    def write(self, text):\n"
            "        self.writes.append(text)\n"
            "        return self.stream.write(text)\n"
            "sys.stdout = Outlet()\n"
            "sys.stdout.write('host prefix\\n')\n"
            "status = mvctl.main(['workflow', 'validate', '--json-arg', sys.argv[1]])\n"
            "sys.stdout.write('host suffix\\n')\n"
            "os.write(2, json.dumps(sys.stdout.writes).encode())\n"
            "raise SystemExit(status)\n"
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        prefix, verdict, suffix = result.stdout.splitlines()
        self.assertTrue(json.loads(verdict)["ok"])
        self.assertEqual((prefix, suffix), ("host prefix", "host suffix"))
        self.assertEqual(json.loads(result.stderr), ["host prefix\n", "host suffix\n"])

    def test_a_blocked_host_prefix_flush_is_a_transport_failure(self):
        result = self.run_child(
            "import errno, sys\n"
            "from metaviewer_agents import mvctl\n"
            "class Outlet:\n"
            "    stream = sys.stdout\n"
            "    fileno = stream.fileno\n"
            "    def flush(self): raise BlockingIOError(errno.EAGAIN, 'host prefix')\n"
            "sys.stdout = Outlet()\n"
            "try:\n"
            "    status = mvctl.main(['workflow', 'validate', '--json-arg', sys.argv[1]])\n"
            "finally:\n"
            "    sys.stdout = sys.__stdout__\n"
            "raise SystemExit(status)\n"
        )
        self.assertEqual(result.returncode, wv.EXIT_USAGE, result.stderr)
        self.assertEqual(result.stdout, "")
        assert_closed_record(self, result.stderr, "internal_error", UNDELIVERABLE_REASON)

    POST_BYTE_WAIT = (
        "            if pending.offset:\n"
        "                if not _await_writable(pending.stream, delivery_expired):\n"
        "                    return None\n"
    )

    def stalled_short_write(self, program, timeout=3):
        path = self.large_document()
        return run_child_throttled(
            ["-c", program, str(path)], interrupt=True, watchdog=timeout
        )[:3]

    def large_document(self):
        graph = base_graph()
        graph["workflow_id"] = "w" * 24_576
        return write_document(self.directory, "large-revision", graph)

    IMPORTED = (
        "import sys\n"
        "from metaviewer_agents import mvctl\n"
        "raise SystemExit(mvctl.main(sys.argv[1:]))\n"
    )

    def assert_paced_verdict(self, command, *, interval=0.01, interrupt=False):
        path = self.large_document()
        argv = [sys.executable, "-B", *command, "workflow", "validate",
                "--json-arg", str(path)]
        with tempfile.TemporaryFile() as sink:
            control = subprocess.run(
                argv, cwd=ROOT, stdin=subprocess.DEVNULL, stdout=sink,
                stderr=subprocess.PIPE, timeout=60,
            )
            self.assertEqual((control.returncode, control.stderr), (wv.EXIT_OK, b""))
            sink.seek(0)
            expected = sink.read(1 << 16)
        self.assertTrue(json.loads(expected)["ok"])
        self.assertEqual(expected.count(b"\n"), 1)

        with subprocess.Popen(
            argv, cwd=ROOT, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, pipesize=4096,
        ) as process:
            observed = bytearray()
            deadline = time.monotonic() + 60
            try:
                self.assertTrue(select.select([process.stdout], [], [], 5)[0])
                if interrupt:
                    process.send_signal(signal.SIGINT)
                while True:
                    time.sleep(interval)
                    remaining = max(0, deadline - time.monotonic())
                    self.assertTrue(select.select([process.stdout], [], [], remaining)[0])
                    page = os.read(process.stdout.fileno(), 4096)
                    if not page:
                        break
                    observed.extend(page)
                    self.assertLessEqual(len(observed), len(expected))
                _, error = process.communicate(timeout=5)
            finally:
                if process.poll() is None:
                    process.kill()
                    process.wait(timeout=5)

        self.assertEqual((process.returncode, error), (wv.EXIT_OK, b""))
        self.assertEqual(len(observed), len(expected), "verdict was truncated")
        self.assertEqual(bytes(observed), expected)

    def test_an_imported_verdict_survives_a_pausing_reader(self):
        self.assert_paced_verdict(["-c", self.IMPORTED])

    def test_the_launcher_delivers_the_same_record_whole(self):
        self.assert_paced_verdict(["-m", "metaviewer_agents.mvctl"])

    def test_progress_after_sigint_restarts_the_stall_deadline(self):
        # A page arrives every 100 ms, but total delivery takes over 250 ms.
        self.assert_paced_verdict(
            ["-m", "metaviewer_agents.mvctl"], interval=0.1, interrupt=True,
        )

    def test_a_cancel_after_the_first_short_write_releases_a_stalled_reader(self):
        status, output, error = self.stalled_short_write(
            "import sys\n"
            "from metaviewer_agents import workflow_validate as wv\n"
            "raise SystemExit(\n"
            "    wv.run(['validate', '--json-arg', sys.argv[1]], True)\n"
            ")\n",
            timeout=2,
        )
        self.assertEqual(status, wv.EXIT_USAGE, error)
        assert_closed_record(self, error.decode(), "internal_error", UNDELIVERABLE_REASON)
        self.assertTrue(output.startswith(b'{"error":null,"evidence":[],"ok":true,'), output[:64])
        self.assertNotIn(b"\n", output, "a partial revision was published whole")

    def test_a_slow_consumer_still_receives_the_whole_verdict(self):
        path = self.large_document()
        status, output, error, _ = run_child_throttled(
            ["-m", "metaviewer_agents.mvctl", "workflow", "validate", "--json-arg", str(path)],
            interrupt=True, resume_after=0.1,
        )
        self.assertEqual(status, wv.EXIT_OK, error)
        self.assertEqual(error, b"")
        self.assertEqual(output.count(b"\n"), 1)
        self.assertEqual(json.loads(output)["result"]["workflow_id"], "w" * 24_576)

    def test_a_blocked_binary_write_does_not_resend_the_record(self):
        path = self.large_document()
        control = run_cli(self.directory, "--json-arg", str(path), timeout=5)
        self.assertEqual(control.returncode, wv.EXIT_OK, control.stderr)
        program = (
            "import sys\n"
            "from metaviewer_agents import mvctl\n"
            "sys.stdout = sys.stdout.buffer\n"
            "raise SystemExit(mvctl.main(['workflow', 'validate', '--json-arg', sys.argv[1]]))\n"
        )
        status, output, error, _ = run_child_throttled(
            ["-c", program, str(path)], resume_after=0.1,
        )
        expected = control.stdout.encode()
        self.assertEqual((status, error, len(output)), (wv.EXIT_OK, b"", len(expected)))
        self.assertEqual(hashlib.sha256(output).digest(), hashlib.sha256(expected).digest())
        self.assertEqual(output, expected)

    def test_without_the_post_byte_cancel_the_stalled_delivery_parks(self):
        # Negative contrast: restore the r11 wait that ignored the cancel once a
        # byte was out. The same probe then never returns.
        prefix = _private_module(
            "workflow_validate", "workflow_validate_without_post_byte_cancel",
            self.POST_BYTE_WAIT,
            "            if pending.offset:\n"
            "                _await_writable(pending.stream)\n",
        )
        program = prefix + (
            "import sys\n"
            "mutant = sys.modules['workflow_validate_without_post_byte_cancel']\n"
            "raise SystemExit(\n"
            "    mutant.run(['validate', '--json-arg', sys.argv[1]], True)\n"
            ")\n"
        )
        status, _, _ = self.stalled_short_write(program)
        self.assertIsNone(status, "the mutant answered a stalled delivery")

    FAIL_AFTER_PARTIAL = (
        "import os\n"
        "write = os.write\n"
        "partial = False\n"
        "def fail_after_partial(fd, payload):\n"
        "    global partial\n"
        "    if fd != 1:\n"
        "        return write(fd, payload)\n"
        "    if partial:\n"
        "        raise RuntimeError('injected transport failure')\n"
        "    partial = True\n"
        "    return write(fd, payload[:5])\n"
        "os.write = fail_after_partial\n"
    )

    def test_a_host_failure_after_a_partial_write_keeps_the_delivery_reason(self):
        # A failure outside the push's own families, raised after the outlet
        # accepted part of the record: the caller must learn that the *verdict*
        # could not be delivered, not that validation failed.
        result = self.run_child(
            "import sys\n"
            "from metaviewer_agents import mvctl\n"
            + self.FAIL_AFTER_PARTIAL
            + "raise SystemExit(\n"
            "    mvctl.main(['workflow', 'validate', '--json-arg', sys.argv[1]])\n"
            ")\n"
        )
        self.assertEqual(result.returncode, wv.EXIT_USAGE, result.stderr)
        self.assertEqual(result.stdout, '{"err')
        assert_closed_record(self, result.stderr, "internal_error", UNDELIVERABLE_REASON)

    def test_without_the_partial_write_guard_the_failure_is_a_validation_error(self):
        # Negative contrast: re-raise every unexpected push failure, which is
        # what the boundary used to do. The caller then reads the validator's
        # reason for a record that never arrived.
        prefix = _private_module(
            "workflow_validate", "workflow_validate_without_partial_guard",
            "            except Exception:\n"
            "                if not pending.offset:\n"
            "                    raise\n"
            "                state = None\n",
            "            except Exception:\n"
            "                raise\n",
        )
        program = (
            "import sys\n"
            + prefix
            + "mutant = sys.modules['workflow_validate_without_partial_guard']\n"
            + self.FAIL_AFTER_PARTIAL
            + "raise SystemExit(mutant.run(['validate', '--json-arg', sys.argv[1]]))\n"
        )
        result = self.run_child(program)
        self.assertEqual(result.returncode, wv.EXIT_USAGE, result.stderr)
        assert_closed_record(
            self, result.stderr, "internal_error", "validation could not complete"
        )

    def test_the_delivery_refusal_is_published_without_the_signal_held(self):
        # The refusal is a blocking write. Publishing it inside the delivery
        # hold would park a full stderr with `SIGINT` masked, which is how the
        # parent's contract for that write was lost.
        report = Path(self.directory) / "mask.json"
        program = (
            "import json, signal, sys\n"
            "from metaviewer_agents import mvctl\n"
            "masked = []\n"
            "class Outlet:\n"
            "    def fileno(self): raise OSError('no descriptor')\n"
            "    def flush(self): return None\n"
            "    def write(self, payload): raise OSError('the outlet is closed')\n"
            "class Err:\n"
            "    stream = sys.stderr\n"
            "    def fileno(self): return self.stream.fileno()\n"
            "    def write(self, payload):\n"
            "        blocked = signal.pthread_sigmask(signal.SIG_BLOCK, [])\n"
            "        masked.append(signal.SIGINT in blocked)\n"
            "        return self.stream.write(payload)\n"
            "    def flush(self): self.stream.flush()\n"
            "sys.stdout = Outlet()\n"
            "sys.stderr = Err()\n"
            "status = mvctl.main(['workflow', 'validate', '--json-arg', sys.argv[1]])\n"
            "with open(sys.argv[2], 'w') as handle:\n"
            "    json.dump({'status': status, 'masked': masked}, handle)\n"
            "raise SystemExit(status)\n"
        )
        result = subprocess.run(
            [sys.executable, "-B", "-c", program, str(self.path), str(report)],
            cwd=str(ROOT), capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(result.returncode, wv.EXIT_USAGE, result.stderr)
        assert_closed_record(self, result.stderr, "internal_error", UNDELIVERABLE_REASON)
        observed = json.loads(report.read_text())
        self.assertEqual(observed["status"], wv.EXIT_USAGE)
        self.assertEqual(observed["masked"], [False], "the refusal was written masked")

    def test_without_the_release_the_delivery_refusal_is_written_masked(self):
        # Negative contrast: hold `SIGINT` across the refusal, as the delivery
        # hold did. The same child reports the write as blocked.
        prefix = _private_module(
            "workflow_validate", "workflow_validate_masked_refusal",
            "        settled = _deliver(record, status, delivered, owns_streams, cancellation)\n"
            "        if settled is None:\n"
            "            # Published after the delivery hold is released: this refusal is a\n"
            "            # blocking write, and no signal may be masked across it.\n"
            "            return _undeliverable(owns_streams)\n",
            "        keep = _defer_sigint()\n"
            "        try:\n"
            "            settled = _deliver(\n"
            "                record, status, delivered, owns_streams, cancellation\n"
            "            )\n"
            "            if settled is None:\n"
            "                return _undeliverable(owns_streams)\n"
            "        finally:\n"
            "            _resume_sigint(keep)\n",
        )
        program = (
            "import json, signal, sys\n"
            + prefix
            + "mutant = sys.modules['workflow_validate_masked_refusal']\n"
            "masked = []\n"
            "class Outlet:\n"
            "    def fileno(self): raise OSError('no descriptor')\n"
            "    def flush(self): return None\n"
            "    def write(self, payload): raise OSError('the outlet is closed')\n"
            "class Err:\n"
            "    stream = sys.stderr\n"
            "    def fileno(self): return self.stream.fileno()\n"
            "    def write(self, payload):\n"
            "        blocked = signal.pthread_sigmask(signal.SIG_BLOCK, [])\n"
            "        masked.append(signal.SIGINT in blocked)\n"
            "        return self.stream.write(payload)\n"
            "    def flush(self): self.stream.flush()\n"
            "sys.stdout = Outlet()\n"
            "sys.stderr = Err()\n"
            "status = mutant.run(['validate', '--json-arg', sys.argv[1]])\n"
            "with open(sys.argv[2], 'w') as handle:\n"
            "    json.dump({'status': status, 'masked': masked}, handle)\n"
            "raise SystemExit(status)\n"
        )
        report = Path(self.directory) / "masked.json"
        result = subprocess.run(
            [sys.executable, "-B", "-c", program, str(self.path), str(report)],
            cwd=str(ROOT), capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(json.loads(report.read_text())["masked"], [True])

    def test_a_binary_host_stdout_receives_the_revision(self):
        # An imported host that redirected stdout to its binary layer takes
        # bytes. The parent served it; the r11 payload choice assumed text and
        # answered `internal_error` instead of the verdict.
        result = self.run_child(
            "import sys\n"
            "from metaviewer_agents import mvctl\n"
            "sys.stdout = sys.stdout.buffer\n"
            "raise SystemExit(\n"
            "    mvctl.main(['workflow', 'validate', '--json-arg', sys.argv[1]])\n"
            ")\n"
        )
        self.assertEqual(result.returncode, wv.EXIT_OK, result.stderr)
        self.assertEqual(result.stderr, "")
        self.assertTrue(json.loads(result.stdout)["ok"])

    def test_a_binary_host_stream_without_a_descriptor_requires_the_encoding_switch(self):
        # Compare the same host adapter with and without the encoding switch.
        mutant = _private_module(
            "workflow_validate", "workflow_validate_without_binary_retry",
            '        payload = payload.encode("utf-8") if isinstance(payload, str) else payload.decode("utf-8")\n'
            "        written = stream.write(payload)\n",
            "        raise\n",
        )
        host = (
            "import sys\n"
            "class Outlet:\n"
            "    write = sys.stdout.buffer.write\n"
            "    flush = sys.stdout.buffer.flush\n"
            "sys.stdout = Outlet()\n"
        )
        control = self.run_child(
            host + "from metaviewer_agents import workflow_validate\n"
            "raise SystemExit(workflow_validate.run(['validate', '--json-arg', sys.argv[1]]))\n"
        )
        self.assertEqual((control.returncode, control.stderr), (wv.EXIT_OK, ""))
        self.assertTrue(json.loads(control.stdout)["ok"])
        result = self.run_child(
            host + mutant + "module = sys.modules['workflow_validate_without_binary_retry']\n"
            "raise SystemExit(module.run(['validate', '--json-arg', sys.argv[1]]))\n"
        )
        self.assertEqual(result.returncode, wv.EXIT_USAGE, result.stderr)
        assert_closed_record(self, result.stderr, "internal_error", UNDELIVERABLE_REASON)


class FrameReaderDescriptorTests(unittest.TestCase):
    """EOF, a cancelled wait and a failed descriptor are three answers.

    The r9 probe measured three regressions in one place: a failed read was
    reported as EOF, so a closed stdin answered nothing and exited 0; a
    descriptor above `FD_SETSIZE` could not be waited on, so its requests were
    dropped the same way while the previous commits answered them; and the
    descriptor was read directly, so a host that had already prefetched into
    `sys.stdin.buffer` lost the frames it left there. A failed wait is now a
    transport failure, the wait polls, and the host's buffer is served first.
    """

    CLOSED_INPUT = (
        "import io, os, sys\n"
        "from metaviewer_agents import sdk_mcp_server\n"
        "raw = io.FileIO(int(sys.argv[1]), 'rb', closefd=False)\n"
        "os.close(int(sys.argv[1]))\n"
        "sys.stdin = io.TextIOWrapper(io.BufferedReader(raw))\n"
        "raise SystemExit(sdk_mcp_server.main())\n"
    )
    OPEN_INPUT = (
        "import io, sys\n"
        "from metaviewer_agents import sdk_mcp_server\n"
        "raw = io.FileIO(int(sys.argv[1]), 'rb', closefd=False)\n"
        "sys.stdin = io.TextIOWrapper(io.BufferedReader(raw))\n"
        "raise SystemExit(sdk_mcp_server.main())\n"
    )
    PREFETCHED_INPUT = (
        "import sys\n"
        "from metaviewer_agents import sdk_mcp_server\n"
        "sys.stdin.buffer.peek(1)\n"
        "raise SystemExit(sdk_mcp_server.main())\n"
    )
    CLOSED_DESCRIPTOR = 900
    HIGH_DESCRIPTOR = 1050

    def setUp(self):
        previous = resource.getrlimit(resource.RLIMIT_NOFILE)
        self.addCleanup(resource.setrlimit, resource.RLIMIT_NOFILE, previous)
        resource.setrlimit(
            resource.RLIMIT_NOFILE, (max(previous[0], 4096), previous[1])
        )

    def frames(self):
        return mcp_frame(mcp_initialize()) + mcp_frame(
            {"jsonrpc": "2.0", "id": 2, "method": "ping", "params": {}}
        )

    def serve_on(self, number, program, payload):
        """Serve `program` with a pipe read end on `number` as its standard input."""
        read_fd, write_fd = os.pipe()
        os.dup2(read_fd, number)
        os.close(read_fd)
        os.set_inheritable(number, True)
        process = subprocess.Popen(
            [sys.executable, "-B", "-c", program, str(number)],
            cwd=str(ROOT),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            pass_fds=(number,),
            text=True,
        )
        os.close(number)
        if payload:
            os.write(write_fd, payload.encode("utf-8"))
        os.close(write_fd)
        output, error = process.communicate(timeout=30)
        return subprocess.CompletedProcess(
            args=process.args,
            returncode=process.returncode,
            stdout=output,
            stderr=error,
        )

    def test_a_closed_input_descriptor_is_a_transport_failure(self):
        result = self.serve_on(self.CLOSED_DESCRIPTOR, self.CLOSED_INPUT, "")
        self.assertEqual(
            result.returncode,
            sdk_mcp_server.EXIT_WRITE_FAILED,
            f"stdout={result.stdout!r} stderr={result.stderr[-400:]!r}",
        )
        self.assertEqual(result.stdout, "")
        self.assertNotIn("Traceback", result.stderr)
        self.assertEqual(result.stderr, "")

    def test_a_descriptor_above_the_select_bound_answers_both_frames(self):
        result = self.serve_on(self.HIGH_DESCRIPTOR, self.OPEN_INPUT, self.frames())
        self.assertEqual(result.returncode, 0, result.stderr[-400:])
        lines = result.stdout.splitlines()
        self.assertEqual(len(lines), 2, result.stdout)
        self.assertEqual([json.loads(line)["id"] for line in lines], [1, 2])
        self.assertEqual(result.stderr, "")

    def test_without_the_typed_failure_the_closed_descriptor_exits_zero(self):
        # Negative contrast: interpret the same failed descriptor check as EOF.
        prefix = _private_module(
            "sdk_mcp_server", "sdk_mcp_server_without_reader_failure",
            "                os.fstat(reader.fileno())\n",
            "                try:\n"
            "                    os.fstat(reader.fileno())\n"
            "                except OSError:\n"
            "                    return 0\n",
        )
        program = prefix + self.CLOSED_INPUT.replace(
            "sdk_mcp_server.main()", "mutant.main()"
        )
        result = self.serve_on(self.CLOSED_DESCRIPTOR, program, "")
        self.assertEqual(result.returncode, 0, result.stderr[-400:])
        self.assertEqual(result.stdout, "")

    def test_without_the_typed_failure_the_unpollable_descriptor_looks_like_eof(self):
        # Negative contrast: the EOF answer the typed failure replaced. The
        # caller's fd passes no descriptor check here - `serve` is entered
        # directly - so only this branch decides what the session reports.
        program = (
            "import asyncio, io, os, sys\n"
            "from metaviewer_agents import sdk_mcp_server\n"
            "class Host(io.RawIOBase):\n"
            "    def fileno(self): return 900\n"
            "    def readable(self): return True\n"
            "    def readinto(self, buffer): return 0\n"
            "sys.stdin = io.TextIOWrapper(io.BufferedReader(Host()))\n"
            "try:\n"
            "    os.close(900)\n"
            "except OSError:\n"
            "    pass\n"
            "try:\n"
            "    status = asyncio.run(sdk_mcp_server.serve(input_prefix=b''))\n"
            "except sdk_mcp_server._ReaderFailure as failure:\n"
            "    print('typed:' + str(failure))\n"
            "    raise SystemExit(1)\n"
            "print('status:%d' % status)\n"
        )
        shipped = subprocess.run(
            [sys.executable, "-B", "-c", program],
            cwd=str(ROOT), stdin=subprocess.DEVNULL,
            capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(shipped.returncode, sdk_mcp_server.EXIT_WRITE_FAILED,
                         shipped.stderr[-400:])
        self.assertEqual(shipped.stdout.strip(),
                         "typed:the input descriptor cannot be polled")
        mutant = _private_module(
            "sdk_mcp_server", "sdk_mcp_server_without_poll_failure",
            '                raise _ReaderFailure("the input descriptor cannot be polled")\n',
            '                return b""\n',
        )
        result = subprocess.run(
            [sys.executable, "-B", "-c",
             mutant + program.replace("sdk_mcp_server.serve(", "mutant.serve(")],
            cwd=str(ROOT), stdin=subprocess.DEVNULL,
            capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(result.returncode, 0, result.stderr[-400:])
        self.assertEqual(result.stdout.strip(), "status:0")

    def test_a_prefetched_frame_is_still_answered(self):
        result = subprocess.run(
            [sys.executable, "-B", "-c", self.PREFETCHED_INPUT],
            cwd=str(ROOT),
            input=self.frames(),
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(result.returncode, 0, result.stderr[-400:])
        lines = result.stdout.splitlines()
        self.assertEqual(len(lines), 2, result.stdout)
        self.assertEqual([json.loads(line)["id"] for line in lines], [1, 2])

    def test_without_the_buffer_drain_the_prefetched_frames_are_dropped(self):
        # Negative contrast: skip the caller's buffer and read the descriptor
        # only. The frames are already in that buffer, so nothing is served and
        # the session ends at the descriptor's EOF - the r9 measurement.
        prefix = _private_module(
            "sdk_mcp_server", "sdk_mcp_server_without_buffer_drain",
            "            buffered = self._read_now(size, True) if self.use_buffer else None\n",
            '            buffered = b""\n',
        )
        program = (
            "import sys\n"
            + prefix
            + "mutant = sys.modules['sdk_mcp_server_without_buffer_drain']\n"
            "sys.stdin.buffer.peek(1)\n"
            "raise SystemExit(mutant.main())\n"
        )
        result = subprocess.run(
            [sys.executable, "-B", "-c", program],
            cwd=str(ROOT),
            input=self.frames(),
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(result.returncode, 0, result.stderr[-400:])
        self.assertEqual(result.stdout, "")

    def test_a_closed_fd_zero_is_rejected_before_the_loop_can_reuse_it(self):
        result = subprocess.run(
            [sys.executable, "-B", "-c",
             "import os\n"
             "from metaviewer_agents import sdk_mcp_server\n"
             "os.close(0)\n"
             "raise SystemExit(sdk_mcp_server.main())\n"],
            cwd=ROOT, stdin=subprocess.DEVNULL, capture_output=True, timeout=5,
        )
        self.assertEqual(result.returncode, sdk_mcp_server.EXIT_WRITE_FAILED)
        self.assertEqual((result.stdout, result.stderr), (b"", b""))

    def test_an_explicit_prefix_transfers_frames_already_in_the_text_decoder(self):
        result = subprocess.run(
            [sys.executable, "-B", "-c",
             "import sys\n"
             "from metaviewer_agents import sdk_mcp_server\n"
             "assert sys.stdin.read(1) == '!'\n"
             "prefix = sys.stdin.readline() + sys.stdin.readline()\n"
             "raise SystemExit(sdk_mcp_server.main(input_prefix=prefix.encode()))\n"],
            cwd=ROOT, input="!" + self.frames(), capture_output=True, text=True, timeout=5,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual([json.loads(line)["id"] for line in result.stdout.splitlines()], [1, 2])
        self.assertEqual(result.stderr, "")

    def test_an_explicit_prefix_can_finish_a_frame_from_the_descriptor(self):
        frame = self.frames().encode()
        result = subprocess.run(
            [sys.executable, "-B", "-c",
             "import sys, threading\n"
             "from metaviewer_agents import sdk_mcp_server\n"
             "prefix = sys.stdin.buffer.raw.read(1)\n"
             "worker = threading.Thread(target=threading.Event().wait, daemon=True)\n"
             "worker.start()\n"
             "raise SystemExit(sdk_mcp_server.main(input_prefix=prefix))\n"],
            cwd=ROOT, input=frame, capture_output=True, timeout=5,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual([json.loads(line)["id"] for line in result.stdout.splitlines()], [1, 2])
        self.assertEqual(result.stderr, b"")

    def test_cancellation_releases_stdin_while_the_host_holds_its_buffer_lock(self):
        program = (
            "import io, json, os, select, sys, threading\n"
            "from metaviewer_agents import sdk_mcp_server\n"
            "class HostInput(io.RawIOBase):\n"
            "    def fileno(self): return 0\n"
            "    def readable(self): return True\n"
            "    def readinto(self, buffer):\n"
            "        if threading.current_thread() is host:\n"
            "            os.write(2, b'HOST-LOCKED\\n')\n"
            "            if not select.select([0], [], [], 5)[0]:\n"
            "                raise TimeoutError\n"
            "        chunk = os.read(0, len(buffer))\n"
            "        buffer[:len(chunk)] = chunk\n"
            "        return len(chunk)\n"
            "sys.stdin = io.TextIOWrapper(io.BufferedReader(HostInput(), buffer_size=1))\n"
            "def host_read():\n"
            "    os.read(int(sys.argv[1]), 1)\n"
            "    os.write(2, b'HOST-FIRST ' + sys.stdin.buffer.read(1) + b'\\n')\n"
            "host = threading.Thread(target=host_read, daemon=True)\n"
            "host.start()\n"
            "status = sdk_mcp_server.main(input_prefix=b'')\n"
            "workers = [t for t in threading.enumerate() if t.name == 'mcp-stdin']\n"
            "os.write(2, json.dumps([status, len(workers)]).encode() + b'\\n')\n"
            "host.join(5)\n"
            "for worker in workers:\n"
            "    worker.join(0.5)\n"
            "remaining = os.read(0, 1) if select.select([0], [], [], 1)[0] else b''\n"
            "os.write(2, b'HOST-SECOND ' + remaining + b'\\n')\n"
            "raise SystemExit(status)\n"
        )

        def line(stream):
            self.assertTrue(select.select([stream], [], [], 5)[0], "no pipe message")
            return stream.readline()

        start_read, start_write = os.pipe()
        try:
            with subprocess.Popen(
                [sys.executable, "-B", "-c", program, str(start_read)],
                cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.PIPE, bufsize=0, pass_fds=(start_read,),
            ) as process:
                try:
                    process.stdin.write(mcp_frame(mcp_initialize()).encode())
                    self.assertEqual(json.loads(line(process.stdout))["id"], 1)
                    os.write(start_write, b"1")
                    self.assertEqual(line(process.stderr), b"HOST-LOCKED\n")
                    # The host now holds the buffer lock across a real pipe
                    # wait. Let the session reach its next input poll.
                    time.sleep(0.1)
                    process.send_signal(signal.SIGINT)
                    state = json.loads(line(process.stderr))
                    process.stdin.write(b"AB")
                    self.assertEqual(line(process.stderr), b"HOST-FIRST A\n")
                    second = line(process.stderr)
                    self.assertEqual(process.wait(timeout=5), CANCELLED_STATUS)
                    self.assertEqual((state, second), ([CANCELLED_STATUS, 0], b"HOST-SECOND B\n"))
                    self.assertEqual(process.stderr.read(4096), b"")
                finally:
                    if process.poll() is None:
                        process.kill()
                        process.wait(timeout=5)
        finally:
            os.close(start_read)
            os.close(start_write)


class FrameReaderAdmissionTests(unittest.TestCase):
    INITIALIZE = mcp_frame(mcp_initialize())
    THREADED = (
        "import sys, threading\n"
        "from metaviewer_agents import sdk_mcp_server\n"
        "threading.Thread(target=threading.Event().wait, daemon=True).start()\n"
    )

    def run_host(self, program, payload=INITIALIZE):
        return subprocess.run(
            [sys.executable, "-B", "-c", program], cwd=ROOT, input=payload,
            capture_output=True, text=True, timeout=2,
        )

    def assert_initialized(self, result):
        self.assertEqual((result.returncode, result.stderr), (0, ""))
        self.assertEqual(json.loads(result.stdout)["id"], 1)

    def assert_transport_failed(self, result):
        self.assertEqual(
            (result.returncode, result.stdout, result.stderr),
            (sdk_mcp_server.EXIT_WRITE_FAILED, "", ""),
        )

    def test_prefetched_stdin_requires_a_handoff_with_an_unrelated_thread(self):
        self.assert_transport_failed(self.run_host(
            self.THREADED
            + "assert sys.stdin.buffer.peek(1)\n"
            + "raise SystemExit(sdk_mcp_server.main())\n"
        ))

    def test_an_explicit_prefix_preserves_prefetched_frames_with_an_unrelated_thread(self):
        self.assert_initialized(self.run_host(
            self.THREADED
            + "assert sys.stdin.buffer.peek(1)\n"
            + "prefix = sys.stdin.buffer.readline()\n"
            + "raise SystemExit(sdk_mcp_server.main(input_prefix=prefix))\n"
        ))

    def test_an_empty_handoff_admits_a_clean_descriptor_with_an_unrelated_thread(self):
        self.assert_initialized(self.run_host(
            self.THREADED + "raise SystemExit(sdk_mcp_server.main(input_prefix=b''))\n"
        ))

    def test_an_absent_stdin_still_serves_a_handover(self):
        self.assert_initialized(self.run_host(
            "import sys\n"
            "from metaviewer_agents import sdk_mcp_server\n"
            "prefix = sys.stdin.buffer.readline()\n"
            "sys.stdin = None\n"
            "raise SystemExit(sdk_mcp_server.main(input_prefix=prefix))\n"
        ))

    def test_without_a_handover_an_absent_stdin_is_an_empty_session(self):
        result = self.run_host(
            "import sys\n"
            "from metaviewer_agents import sdk_mcp_server\n"
            "sys.stdin = None\n"
            "raise SystemExit(sdk_mcp_server.main())\n",
            payload="",
        )
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, "", ""))

    def test_a_blocking_descriptor_less_input_is_refused_before_the_read(self):
        self.assert_transport_failed(self.run_host(
            "import io, sys, threading\n"
            "from metaviewer_agents import sdk_mcp_server\n"
            "class HostInput(io.RawIOBase):\n"
            "    def readable(self): return True\n"
            "    def readinto(self, buffer): threading.Event().wait()\n"
            "sys.stdin = io.BufferedReader(HostInput())\n"
            "raise SystemExit(sdk_mcp_server.main())\n",
            payload="",
        ))

    def test_a_blocking_descriptor_less_sink_is_refused_before_the_write(self):
        self.assert_transport_failed(self.run_host(
            "import io, sys, threading\n"
            "from metaviewer_agents import sdk_mcp_server\n"
            "class HostOutput(io.RawIOBase):\n"
            "    def writable(self): return True\n"
            "    def write(self, payload): threading.Event().wait()\n"
            "sys.stdout = HostOutput()\n"
            "raise SystemExit(sdk_mcp_server.main())\n"
        ))

    def test_memory_backed_input_and_output_serve_a_complete_frame(self):
        self.assert_initialized(self.run_host(
            "import io, sys\n"
            "from metaviewer_agents import sdk_mcp_server\n"
            "outlet = sys.stdout.buffer\n"
            "sys.stdin = io.BufferedReader(io.BytesIO(sys.stdin.buffer.readline()))\n"
            "sys.stdout = io.BytesIO()\n"
            "status = sdk_mcp_server.main()\n"
            "outlet.write(sys.stdout.getvalue())\n"
            "outlet.flush()\n"
            "raise SystemExit(status)\n"
        ))

    INPUT_GUARD = (
        "    if reader is None and sys.stdin is not None:\n"
        "        return EXIT_WRITE_FAILED\n"
    )

    def test_an_unsupported_input_object_is_a_transport_failure(self):
        # An input this server cannot read is a failed transport, not an empty
        # session: the caller must not read the missing reply as a served call.
        self.assert_transport_failed(self.run_host(
            "import io, sys\n"
            "from metaviewer_agents import sdk_mcp_server\n"
            "sys.stdin = io.StringIO(sys.stdin.read())\n"
            "raise SystemExit(sdk_mcp_server.main())\n"
        ))

    def test_without_the_input_guard_the_unsupported_stream_is_an_empty_session(self):
        # Negative contrast: drop only the refusal, so the unreadable object
        # reaches the reader as an absent stream and the session exits 0.
        prefix = _private_module(
            "sdk_mcp_server", "sdk_mcp_server_without_input_guard",
            self.INPUT_GUARD, "",
        )
        result = self.run_host(prefix + (
            "import io, sys\n"
            "mutant = sys.modules['sdk_mcp_server_without_input_guard']\n"
            "sys.stdin = io.StringIO(sys.stdin.read())\n"
            "raise SystemExit(mutant.main())\n"
        ))
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, "", ""))

    DESCRIPTOR_GUARD = (
        "    except (OSError, ValueError, AttributeError):\n"
        "        return None\n"
    )

    def closed_stdout_probe(self, module, prefix=""):
        """Serve with a closed stream object as stdout and report the status."""
        program = prefix + (
            "import asyncio, io, os, sys\n"
            "from metaviewer_agents import sdk_mcp_server\n"
            "outlet = sys.stdout.buffer\n"
            "kept = sys.stdout\n"
            "sink = open(os.devnull, 'wb')\n"
            "sink.close()\n"
            "sys.stdin = io.BytesIO(b'')\n"
            "sys.stdout = sink\n"
            "try:\n"
            f"    status = asyncio.run({module}.serve())\n"
            "finally:\n"
            "    sys.stdout = kept\n"
            "outlet.write(str(status).encode())\n"
            "outlet.flush()\n"
        )
        return subprocess.run(
            [sys.executable, "-B", "-c", program], cwd=ROOT,
            capture_output=True, text=True, timeout=30,
        )

    def test_a_closed_stdout_object_is_a_transport_failure(self):
        # `serve` is exported and returns a status: a closed stream object is a
        # descriptor this session cannot use, never an exception in the host.
        result = self.closed_stdout_probe("sdk_mcp_server")
        self.assertEqual(
            (result.returncode, result.stdout, result.stderr),
            (0, str(sdk_mcp_server.EXIT_WRITE_FAILED), ""),
        )

    def test_without_the_descriptor_guard_the_closed_stream_raises_in_the_host(self):
        prefix = _private_module(
            "sdk_mcp_server", "sdk_mcp_server_without_descriptor_guard",
            self.DESCRIPTOR_GUARD, "    except (AttributeError,):\n        return None\n",
        )
        result = self.closed_stdout_probe(
            "sys.modules['sdk_mcp_server_without_descriptor_guard']", prefix
        )
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn("ValueError", result.stderr)
        self.assertEqual(result.stdout, "")


class McpFrameDeliveryTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory(prefix="wfv-frame-"))
        graph = base_graph()
        graph["workflow_id"] = "w" * 24_576
        path = write_document(directory, "large-frame", graph)
        initialize = mcp_frame(mcp_initialize())
        self.payload = initialize + mcp_frame(mcp_validate(path))
        control = run_mcp(self.payload, timeout=5)
        self.assertEqual((control.returncode, control.stderr), (0, ""))
        self.expected = control.stdout.encode()
        self.first = self.expected.index(b"\n") + 2

    def launch(self, **options):
        return run_child_throttled(
            ["-m", "metaviewer_agents.sdk_mcp_server"],
            payload=self.payload.encode(), first=self.first, **options,
        )

    def test_a_stalled_frame_reader_ends_with_a_write_failure(self):
        status, output, error, _ = self.launch(interrupt=True)
        self.assertEqual((status, error), (sdk_mcp_server.EXIT_WRITE_FAILED, b""))
        self.assertEqual(output.count(b"\n"), 1)
        self.assertTrue(self.expected.startswith(output))

    def test_the_frame_write_deadline_expires_without_a_signal(self):
        status, output, error, _ = self.launch()
        self.assertEqual((status, error), (sdk_mcp_server.EXIT_WRITE_FAILED, b""))
        self.assertTrue(self.expected.startswith(output))
        self.assertEqual(output.count(b"\n"), 1)

    def test_the_whole_frame_is_delivered_after_backpressure(self):
        status, output, error, _ = self.launch(resume_after=0.1)
        self.assertEqual((status, error), (0, b""))
        self.assertEqual(output, self.expected)


class SlowReaderFrameTests(unittest.TestCase):
    """A reader that keeps draining gets the whole frame, however slowly.

    The deadline on a reply write bounds a stall, not the write. A record the
    session gives up on is cut off on the wire, where no client can parse it and
    no record follows to say why, so the same bytes are measured here against a
    drain that outlives the whole window.
    """

    WIDTH = 400_000
    STALL_RESET = (
        "                deadline = asyncio.get_running_loop().time() + _FRAME_WRITE_SECONDS\n"
    )

    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory(prefix="wfv-slow-"))
        graph = base_graph()
        graph["workflow_id"] = "w" * self.WIDTH
        path = write_document(directory, "wide-frame", graph)
        self.payload = (
            mcp_frame(mcp_initialize()).encode() + mcp_frame(mcp_validate(path)).encode()
        )

    def drain(self, argv, chunk=1 << 15, interval=0.1, timeout=30):
        """Read a child's outlet in fixed chunks with a fixed pause between."""
        started = time.monotonic()
        with subprocess.Popen(
            [sys.executable, "-B", *argv], cwd=ROOT, stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=0,
        ) as process:
            try:
                process.stdin.write(self.payload)
                process.stdin.close()
                process.stdin = None
                observed = bytearray()
                while True:
                    piece = os.read(process.stdout.fileno(), chunk)
                    if not piece:
                        break
                    observed.extend(piece)
                    time.sleep(interval)
                rest, error = process.communicate(timeout=timeout)
                return (
                    process.returncode,
                    bytes(observed) + rest,
                    error,
                    time.monotonic() - started,
                )
            finally:
                if process.poll() is None:
                    process.kill()
                    process.wait(timeout=5)

    def test_a_slow_but_draining_reader_receives_the_whole_frame(self):
        status, output, error, elapsed = self.drain(
            ["-m", "metaviewer_agents.sdk_mcp_server"]
        )
        self.assertEqual((status, error), (0, b""))
        self.assertTrue(output.endswith(b"\n"), "the frame was cut off on the wire")
        self.assertEqual(output.count(b"\n"), 2)
        reply = json.loads(output.splitlines()[1])["result"]["structuredContent"]
        self.assertEqual(reply["result"]["workflow_id"], "w" * self.WIDTH)
        self.assertGreater(elapsed, sdk_mcp_server._FRAME_WRITE_SECONDS)

    def test_without_the_stall_reset_a_slow_reader_gets_a_truncated_frame(self):
        # Negative contrast: restore the deadline measured from the first byte,
        # which this drain outlives. The record is then cut off mid-frame.
        prefix = _private_module(
            "sdk_mcp_server", "sdk_mcp_server_without_stall_reset",
            self.STALL_RESET, "",
        )
        program = prefix + (
            "import sys\n"
            "raise SystemExit(sys.modules['sdk_mcp_server_without_stall_reset'].main())\n"
        )
        status, output, error, _ = self.drain(["-c", program])
        self.assertEqual(status, sdk_mcp_server.EXIT_WRITE_FAILED, error)
        self.assertFalse(output.endswith(b"\n"), "the mutant completed the frame")


class FrameCancellationTests(unittest.TestCase):
    """A cancel before the first frame byte leaves through the cancellation.

    `serve` is exported and returns a status, so both cancellation windows are
    part of its contract: one that lands before the outlet accepted a byte
    decides nothing and reaches the host as `CancelledError`, while one inside a
    partial frame cannot retract what the pipe holds and reports the transport
    failure instead.
    """

    CANCEL_GUARD = (
        "    except asyncio.CancelledError:\n"
        "        if len(pending) == len(payload):\n"
        "            raise\n"
        "        return False\n"
    )

    def outcome(self, module):
        """Cancel one `serve()` call against a full outlet and name the result."""
        read_fd, write_fd = os.pipe()
        sink = None
        try:
            os.set_blocking(write_fd, False)
            try:
                while True:
                    os.write(write_fd, b"x" * 4096)
            except BlockingIOError:
                pass
            finally:
                os.set_blocking(write_fd, True)
            sink = os.fdopen(write_fd, "wb", buffering=0)
            saved = sys.stdin, sys.stdout
            sys.stdin = io.BytesIO(mcp_frame(mcp_initialize()).encode())
            sys.stdout = sink

            async def cancellable():
                task = asyncio.ensure_future(module.serve())
                await asyncio.sleep(0.2)
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    return "cancelled"
                return "returned"

            try:
                return asyncio.run(cancellable())
            finally:
                sys.stdin, sys.stdout = saved
        finally:
            if sink is not None:
                sink.close()
            os.close(read_fd)

    def test_a_cancel_before_the_first_frame_byte_ends_as_a_cancellation(self):
        self.assertEqual(self.outcome(sdk_mcp_server), "cancelled")

    def test_without_the_cancel_guard_the_frame_ends_as_a_write_failure(self):
        # Negative contrast: every cancellation becomes a transport failure.
        mutant = mutated_module(
            "sdk_mcp_server_without_cancel_guard",
            self.CANCEL_GUARD,
            "    except asyncio.CancelledError:\n        return False\n",
            source_file=sdk_mcp_server.__file__,
        )
        self.addCleanup(sys.modules.pop, mutant.__name__, None)
        self.assertEqual(self.outcome(mutant), "returned")


class OversizedReplyTests(unittest.TestCase):
    """A result too wide for one frame is answered, not dropped.

    A `tools/call` reply carries the Revision twice, so a document well inside
    the published input cap can encode to more than `MAX_FRAME_BYTES`. A caller
    reads one record per request: a session that ends with no record at all is
    indistinguishable from a crash and carries none of the recovery fields the
    published refusal promises.
    """

    WIDE = 600_000
    NARROW = 400_000
    RECORD = (
        "                record = _undeliverable(response, len(output) + 1 > MAX_FRAME_BYTES)\n"
    )

    def setUp(self):
        self.directory = self.enterContext(tempfile.TemporaryDirectory(prefix="wfv-wide-"))

    def payload(self, width):
        graph = base_graph()
        graph["workflow_id"] = "w" * width
        path = write_document(self.directory, f"document-{width}", graph)
        return mcp_frame(mcp_initialize()) + mcp_frame(mcp_validate(path))

    def test_a_result_wider_than_one_frame_is_answered_with_the_closed_record(self):
        result = run_mcp(self.payload(self.WIDE), timeout=30)
        self.assertEqual(
            (result.returncode, result.stderr),
            (sdk_mcp_server.EXIT_WRITE_FAILED, ""),
        )
        frames = [json.loads(line) for line in result.stdout.splitlines()]
        self.assertEqual([frame["id"] for frame in frames], [1, 2])
        assert_recovery_fields(
            self, frames[1]["error"], sdk_mcp_server._ERR_INTERNAL,
            sdk_mcp_server._TEXT_OVERSIZE, sdk_mcp_server._REASON_RESULT,
        )

    def test_the_same_document_below_the_bound_is_delivered_whole(self):
        result = run_mcp(self.payload(self.NARROW), timeout=30)
        self.assertEqual((result.returncode, result.stderr), (0, ""))
        frames = [json.loads(line) for line in result.stdout.splitlines()]
        self.assertEqual(len(frames), 2)
        reply = frames[1]["result"]["structuredContent"]
        self.assertEqual(reply["result"]["workflow_id"], "w" * self.NARROW)

    def test_without_the_closed_record_the_wide_call_is_never_answered(self):
        # Negative contrast: drop only the replacement record, so the same
        # `tools/call` leaves the session with no reply for it at all.
        prefix = _private_module(
            "sdk_mcp_server", "sdk_mcp_server_without_unframable_record",
            self.RECORD, '                record = b""\n',
        )
        program = prefix + (
            "import sys\n"
            "raise SystemExit(sys.modules['sdk_mcp_server_without_unframable_record'].main())\n"
        )
        result = subprocess.run(
            [sys.executable, "-B", "-c", program], cwd=ROOT,
            input=self.payload(self.WIDE), capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(result.returncode, sdk_mcp_server.EXIT_WRITE_FAILED)
        self.assertEqual(len(result.stdout.splitlines()), 1)
        self.assertEqual(result.stderr, "")


class CallerOutputStreamTests(unittest.TestCase):
    """An imported call never acts on output this invocation did not write.

    The r9 probe put the host's pending output in front of a full pipe and then
    called the CLI: with a blocking pipe the call hung in the shutdown
    retirement, and with a non-blocking one it replaced the host's descriptor
    and dropped the bytes. Retirement now probes in non-blocking mode and hands
    a full outlet back to its owner; only the executable, which owns its
    streams and is leaving, retires one.

    The r10 probe reached the two paths that still acted on a caller's stream: a
    `SIGINT` during the delivery wait, where the cancellation refusal replaced
    fd 1 with the null device and the host's buffered line never left, and a
    push that failed, which retired the caller's descriptor the same way. Both
    now take the same ownership decision as the retirement, so the host keeps
    its descriptor and the bytes it still holds.
    """

    HOST = (
        "import os, sys, time\n"
        "from metaviewer_agents import mvctl\n"
        "sys.stdout.write('HOST-BYTES\\n')\n"
        "status = mvctl.main(['workflow', 'validate'])\n"
        "os.write(2, ('HOST-RETURNED %d\\n' % status).encode())\n"
        "deadline = time.time() + 20\n"
        "while True:\n"
        "    try:\n"
        "        sys.stdout.flush()\n"
        "        break\n"
        "    except BlockingIOError:\n"
        "        if time.time() > deadline:\n"
        "            break\n"
        "        time.sleep(0.01)\n"
        "os.write(2, b'HOST-FLUSHED\\n')\n"
        "raise SystemExit(0)\n"
    )
    EXECUTABLE = (
        "import sys\n"
        "from metaviewer_agents import workflow_validate as wv\n"
        "sys.stdout.write('EXECUTABLE-BYTES\\n')\n"
        "raise SystemExit(wv.main(['validate'], owns_streams=True))\n"
    )

    def fill(self):
        """A stdout pipe that is already full when the child starts."""
        read_fd, write_fd = os.pipe()
        os.set_blocking(write_fd, False)
        while True:
            try:
                os.write(write_fd, b"#" * 4096)
            except BlockingIOError:
                break
        return read_fd, write_fd

    def drain_all(self, read_fd, seconds):
        """Read the pipe without blocking until it is quiet or closed."""
        drained = b""
        deadline = time.time() + seconds
        while time.time() < deadline:
            try:
                chunk = os.read(read_fd, 1 << 16)
            except BlockingIOError:
                time.sleep(0.01)
                continue
            if not chunk:
                break
            drained += chunk
        return drained

    def drain_until(self, read_fd, prefix, timeout):
        """Read the pipe without blocking until `prefix` appears."""
        drained = b""
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                chunk = os.read(read_fd, 1 << 16)
            except BlockingIOError:
                chunk = None
            if chunk:
                drained += chunk
                if prefix in drained:
                    break
            elif chunk == b"":
                break
            else:
                time.sleep(0.01)
        return drained

    def await_line(self, process, prefix, timeout):
        """Wait for one marker line on the child's raw stderr pipe."""
        deadline = time.time() + timeout
        while time.time() < deadline:
            ready, _, _ = select.select([process.stderr], [], [], 0.05)
            if ready:
                line = process.stderr.readline()
                if line:
                    text = line.decode("utf-8", "replace").strip()
                    if text.startswith(prefix):
                        return text
            elif process.poll() is not None:
                break
        return None

    def run_imported(self, nonblocking, timeout=15):
        read_fd, write_fd = self.fill()
        os.set_blocking(write_fd, not nonblocking)
        process = subprocess.Popen(
            [sys.executable, "-B", "-c", self.HOST],
            cwd=str(ROOT),
            stdin=subprocess.DEVNULL,
            stdout=write_fd,
            stderr=subprocess.PIPE,
            bufsize=0,
        )
        os.close(write_fd)
        try:
            flags = fcntl.fcntl(read_fd, fcntl.F_GETFL)
            fcntl.fcntl(read_fd, fcntl.F_SETFL, flags | os.O_NONBLOCK)
            returned = self.await_line(process, "HOST-RETURNED", timeout)
            drained = self.drain_until(read_fd, b"HOST-BYTES", timeout)
            flushed = self.await_line(process, "HOST-FLUSHED", timeout)
        finally:
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=10)
            process.stderr.close()
            os.close(read_fd)
        return returned, drained, flushed, process.returncode

    def assert_host_output_survives(self, nonblocking):
        returned, drained, flushed, status = self.run_imported(nonblocking)
        kind = "non-blocking" if nonblocking else "blocking"
        self.assertEqual(
            returned,
            "HOST-RETURNED 2",
            f"the imported call did not return on a full {kind} pipe",
        )
        self.assertIn(
            b"HOST-BYTES", drained, f"the host's own output was dropped: {kind}"
        )
        self.assertEqual(
            flushed,
            "HOST-FLUSHED",
            f"the host's stream was not usable after the call: {kind}",
        )
        self.assertEqual(status, 0)

    def test_an_imported_refusal_keeps_a_full_blocking_outlet(self):
        self.assert_host_output_survives(nonblocking=False)

    def test_an_imported_refusal_keeps_a_full_nonblocking_outlet(self):
        self.assert_host_output_survives(nonblocking=True)

    def test_imported_entry_points_keep_buffered_host_bytes_on_a_broken_pipe(self):
        program = (
            "import os, stat, sys\n"
            "from metaviewer_agents import mvctl, sdk_mcp_server\n"
            "command = sys.argv[1]\n"
            "read_end, write_end = os.pipe()\n"
            "os.close(read_end)\n"
            "original = os.dup(1)\n"
            "os.dup2(write_end, 1)\n"
            "os.close(write_end)\n"
            "sys.stdout.write('HOST-BYTES\\n')\n"
            "if command == 'cli':\n"
            "    status = mvctl.main(['workflow', 'validate'])\n"
            "else:\n"
            "    status = sdk_mcp_server.main()\n"
            "assert stat.S_ISFIFO(os.fstat(1).st_mode)\n"
            "os.dup2(original, 1)\n"
            "os.close(original)\n"
            "sys.stdout.flush()\n"
            "raise SystemExit(status)\n"
        )
        for command, expected in (("cli", wv.EXIT_USAGE), ("mcp", 0)):
            with self.subTest(command=command):
                result = subprocess.run(
                    [sys.executable, "-B", "-c", program, command],
                    cwd=ROOT, stdin=subprocess.DEVNULL, capture_output=True,
                    text=True, timeout=5,
                )
                self.assertEqual(result.returncode, expected, result.stderr)
                self.assertEqual(result.stdout, "HOST-BYTES\n")
                if command == "cli":
                    assert_closed_record(self, result.stderr, "usage_error", "invalid command line")
                else:
                    self.assertEqual(result.stderr, "")

    def test_without_the_ownership_the_full_outlet_discards_host_bytes(self):
        # Negative contrast: retire a merely-full outlet for every caller and
        # change nothing else. The caller's descriptor is replaced and the bytes
        # it was going to write are gone - the r9 measurement. The shipped
        # guard, exercised by the two cases above, leaves both in place.
        mutant = mutated_module(
            "workflow_validate_without_outlet_ownership",
            "    if not owns_streams:\n"
            "        return\n",
            "    pass\n",
        )
        self.addCleanup(sys.modules.pop, mutant.__name__, None)
        read_fd, write_fd = self.fill()
        os.set_blocking(write_fd, True)
        self.addCleanup(os.close, read_fd)
        self.addCleanup(os.close, write_fd)
        stream = io.TextIOWrapper(
            io.BufferedWriter(io.FileIO(write_fd, "w", closefd=False)),
            write_through=False,
        )
        original = sys.stdout
        try:
            sys.stdout = stream
            stream.write("HOST-BYTES\n")
            mutant.retire_unusable_stdout(False)
        finally:
            sys.stdout = original
        self.assertFalse(
            stat.S_ISFIFO(os.fstat(write_fd).st_mode),
            "the mutant left the caller's descriptor in place",
        )
        flags = fcntl.fcntl(read_fd, fcntl.F_GETFL)
        fcntl.fcntl(read_fd, fcntl.F_SETFL, flags | os.O_NONBLOCK)
        self.assertNotIn(b"HOST-BYTES", self.drain_all(read_fd, 1.0))

    def test_the_executable_retires_its_own_full_outlet(self):
        read_fd, write_fd = self.fill()
        os.set_blocking(write_fd, True)
        self.addCleanup(os.close, read_fd)
        process = subprocess.Popen(
            [sys.executable, "-B", "-c", self.EXECUTABLE],
            cwd=str(ROOT),
            stdin=subprocess.DEVNULL,
            stdout=write_fd,
            stderr=subprocess.PIPE,
        )
        os.close(write_fd)
        try:
            error = process.communicate(timeout=20)[1].decode("utf-8", "replace")
        except subprocess.TimeoutExpired:
            process.kill()
            error = process.communicate()[1].decode("utf-8", "replace")
            self.fail(f"the executable parked on a full outlet: {error[-400:]}")
        self.assertEqual(process.returncode, wv.EXIT_USAGE, error[-400:])
        assert_closed_record(self, error, "usage_error", "invalid command line")

    # Two host programs for the paths the r10 probe measured. Both call
    # `workflow_validate.run` with `owns_streams` at its default, which is the
    # call `mvctl.main` delegates to for an importing host, so each pair below
    # varies one statement of the boundary and nothing else.
    CANCEL_HOST = (
        "import os, stat, sys, time\n"
        "from metaviewer_agents import workflow_validate\n"
        "{prefix}"
        "{binding}"
        "real_defer = wv._defer_sigint\n"
        "announced = []\n"
        "def defer_and_announce():\n"
        "    mask = real_defer()\n"
        "    if not announced:\n"
        "        open(sys.argv[2], 'w').write('ready')\n"
        "        announced.append(True)\n"
        "    return mask\n"
        "wv._defer_sigint = defer_and_announce\n"
        "sys.stdout.write('HOST-BYTES\\n')\n"
        "status = wv.run(['validate', '--json-arg', sys.argv[1]])\n"
        "os.write(2, ('HOST-STATUS %d\\n' % status).encode())\n"
        "os.write(2, ('HOST-KIND %o\\n' % stat.S_IFMT(os.fstat(1).st_mode)).encode())\n"
        "deadline = time.time() + 20\n"
        "while True:\n"
        "    try:\n"
        "        sys.stdout.flush()\n"
        "        break\n"
        "    except BlockingIOError:\n"
        "        if time.time() > deadline:\n"
        "            break\n"
        "        time.sleep(0.01)\n"
        "os.write(2, b'HOST-FLUSHED\\n')\n"
        "raise SystemExit(0)\n"
    )
    FAILED_WRITE_HOST = (
        "import os, stat, sys\n"
        "from metaviewer_agents import workflow_validate\n"
        "{prefix}"
        "{binding}"
        "status = wv.run(['validate', '--json-arg', sys.argv[1]])\n"
        "os.write(2, ('PUSH-STATUS %d\\n' % status).encode())\n"
        "os.write(2, ('PUSH-KIND %o\\n' % stat.S_IFMT(os.fstat(1).st_mode)).encode())\n"
        "os._exit(0)\n"
    )
    REFUSAL_HOST = (
        "import os, stat, sys\n"
        "from metaviewer_agents import workflow_validate\n"
        "{prefix}"
        "{binding}"
        "read_end, write_end = os.pipe()\n"
        "os.close(read_end)\n"
        "os.dup2(write_end, 2)\n"
        "os.close(write_end)\n"
        "status = wv.run(['validate', '--json-arg', sys.argv[1]])\n"
        "os.write(1, ('REFUSAL-STATUS %d\\n' % status).encode())\n"
        "os.write(1, ('REFUSAL-KIND %o\\n' % stat.S_IFMT(os.fstat(2).st_mode)).encode())\n"
        "os._exit(0)\n"
    )

    def host_program(self, template, prefix="", module_name=None):
        """Fill one host template with the module its child must run."""
        binding = (
            "wv = workflow_validate\n"
            if module_name is None
            else "wv = sys.modules[%r]\n" % module_name
        )
        return template.format(prefix=prefix, binding=binding)

    def records(self, error):
        """The closed records of one child's stderr."""
        return [line for line in error.splitlines() if line.startswith("{")]

    def run_imported_cancel(self, prefix="", module_name=None, timeout=20):
        """Deliver one real `SIGINT` to an imported run on a full outlet.

        The signal lands in the delivery wait, announced from inside
        `_defer_sigint`, and the pipe is drained from then on so the host can
        deliver the line its own stream still holds.
        """
        directory = tempfile.mkdtemp(prefix="wfv-cancel-outlet-")
        self.addCleanup(shutil.rmtree, directory, True)
        document = write_document(directory, "valid", base_graph())
        ready = Path(directory) / "ready"
        read_fd, write_fd = self.fill()
        os.set_blocking(write_fd, True)
        process = subprocess.Popen(
            [
                sys.executable,
                "-B",
                "-c",
                self.host_program(self.CANCEL_HOST, prefix, module_name),
                str(document),
                str(ready),
            ],
            cwd=str(ROOT),
            stdin=subprocess.DEVNULL,
            stdout=write_fd,
            stderr=subprocess.PIPE,
            bufsize=0,
        )
        os.close(write_fd)
        flags = fcntl.fcntl(read_fd, fcntl.F_GETFL)
        fcntl.fcntl(read_fd, fcntl.F_SETFL, flags | os.O_NONBLOCK)
        drained = b""
        try:
            deadline = time.time() + 15
            while (
                not ready.exists()
                and time.time() < deadline
                and process.poll() is None
            ):
                time.sleep(0.02)
            self.assertTrue(
                ready.exists(), "the child never reached the delivery wait"
            )
            time.sleep(0.3)
            process.send_signal(signal.SIGINT)
            deadline = time.time() + timeout
            while time.time() < deadline:
                try:
                    chunk = os.read(read_fd, 1 << 16)
                except BlockingIOError:
                    chunk = None
                if chunk:
                    drained += chunk
                    continue
                if chunk == b"":
                    break
                time.sleep(0.01)
        finally:
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=10)
            error = process.stderr.read().decode("utf-8", "replace")
            process.stderr.close()
            os.close(read_fd)
        return process.returncode, drained, error

    def run_imported_failed_write(self, prefix="", module_name=None):
        """Run one imported call whose stdout has no reader left.

        The read end is closed before the child starts, so the record's first
        `os.write` is the `EPIPE` this case is about: nothing can be delivered
        either way, and only the descriptor's fate differs.
        """
        directory = tempfile.mkdtemp(prefix="wfv-failed-outlet-")
        self.addCleanup(shutil.rmtree, directory, True)
        document = write_document(directory, "valid", base_graph())
        read_fd, write_fd = os.pipe()
        os.close(read_fd)
        process = subprocess.Popen(
            [
                sys.executable,
                "-B",
                "-c",
                self.host_program(self.FAILED_WRITE_HOST, prefix, module_name),
                str(document),
            ],
            cwd=str(ROOT),
            stdin=subprocess.DEVNULL,
            stdout=write_fd,
            stderr=subprocess.PIPE,
            bufsize=0,
        )
        os.close(write_fd)
        error = process.communicate(timeout=20)[1].decode("utf-8", "replace")
        return process.returncode, error

    def test_an_imported_cancel_keeps_a_full_outlet_and_its_bytes(self):
        status, drained, error = self.run_imported_cancel()
        self.assertEqual(status, 0, error[-400:])
        self.assertIn("HOST-STATUS %d" % CANCELLED_STATUS, error)
        self.assertIn(
            "HOST-KIND %o" % stat.S_IFIFO,
            error,
            "the cancellation replaced the caller's descriptor",
        )
        self.assertIn("HOST-FLUSHED", error)
        self.assertIn(
            b"HOST-BYTES", drained, "the cancellation dropped the host's own output"
        )
        records = self.records(error)
        self.assertEqual(len(records), 1, error[-400:])
        assert_closed_record(self, records[0], "cancelled", CANCELLED_REASON)

    def test_without_the_cancel_ownership_the_hosts_outlet_is_replaced(self):
        # Negative control: quiet the caller's stdout on every cancellation and
        # change nothing else. The descriptor becomes the null device, the line
        # the host still held is gone, and the host's own flush reports success -
        # the r10 measurement.
        name = "workflow_validate_without_cancel_ownership"
        prefix = _private_module(
            "workflow_validate",
            name,
            "    if owns_streams:\n        silence_stream(sys.stdout)\n",
            "    silence_stream(sys.stdout)\n",
        )
        status, drained, error = self.run_imported_cancel(prefix, name)
        self.assertEqual(status, 0, error[-400:])
        self.assertIn("HOST-STATUS %d" % CANCELLED_STATUS, error)
        self.assertIn("HOST-KIND %o" % stat.S_IFCHR, error)
        self.assertNotIn(b"HOST-BYTES", drained)

    def test_an_imported_failed_write_keeps_the_hosts_descriptor(self):
        status, error = self.run_imported_failed_write()
        self.assertEqual(status, 0, error[-400:])
        self.assertIn("PUSH-STATUS %d" % wv.EXIT_USAGE, error)
        self.assertIn(
            "PUSH-KIND %o" % stat.S_IFIFO,
            error,
            "the failed write replaced the caller's descriptor",
        )
        records = self.records(error)
        self.assertEqual(len(records), 1, error[-400:])
        assert_closed_record(self, records[0], "internal_error", UNDELIVERABLE_REASON)

    def test_without_the_push_ownership_the_failed_write_retires_the_descriptor(self):
        # Negative control: retire the stream of a failed push for every caller
        # and change nothing else. The imported caller loses the descriptor,
        # which is the r10 measurement for this site.
        name = "workflow_validate_without_push_ownership"
        prefix = _private_module(
            "workflow_validate",
            name,
            "            if self.owns_streams:\n"
            "                silence_stream(self.stream)\n",
            "            silence_stream(self.stream)\n",
        )
        status, error = self.run_imported_failed_write(prefix, name)
        self.assertEqual(status, 0, error[-400:])
        self.assertIn("PUSH-STATUS %d" % wv.EXIT_USAGE, error)
        self.assertIn("PUSH-KIND %o" % stat.S_IFCHR, error)

    def run_imported_refusal(self, prefix="", module_name=None):
        """Run one imported call whose stderr has no reader left.

        The refusal is the only record this call publishes, so the failed write
        decides nothing but the descriptor's fate: the host still owns it.
        """
        directory = tempfile.mkdtemp(prefix="wfv-refusal-outlet-")
        self.addCleanup(shutil.rmtree, directory, True)
        missing = Path(directory) / "absent.json"
        process = subprocess.Popen(
            [
                sys.executable,
                "-B",
                "-c",
                self.host_program(self.REFUSAL_HOST, prefix, module_name),
                str(missing),
            ],
            cwd=str(ROOT),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            bufsize=0,
        )
        output = process.communicate(timeout=20)[0].decode("utf-8", "replace")
        return process.returncode, output

    def test_an_imported_failed_refusal_keeps_the_hosts_stderr(self):
        status, output = self.run_imported_refusal()
        self.assertEqual(status, 0, output[-400:])
        self.assertIn("REFUSAL-STATUS %d" % wv.EXIT_USAGE, output)
        self.assertIn(
            "REFUSAL-KIND %o" % stat.S_IFIFO,
            output,
            "the failed refusal replaced the caller's descriptor",
        )

    def test_without_the_refusal_ownership_the_failed_refusal_retires_stderr(self):
        # Negative contrast: quiet the stream of a failed refusal for every
        # caller and change nothing else. An imported host then loses its own
        # stderr, silently, on a write the boundary could not deliver.
        name = "workflow_validate_without_refusal_ownership"
        prefix = _private_module(
            "workflow_validate",
            name,
            "    if owns_streams:\n"
            "        silence_stream(stream)\n",
            "    silence_stream(stream)\n",
        )
        status, output = self.run_imported_refusal(prefix, name)
        self.assertEqual(status, 0, output[-400:])
        self.assertIn("REFUSAL-STATUS %d" % wv.EXIT_USAGE, output)
        self.assertIn("REFUSAL-KIND %o" % stat.S_IFCHR, output)


if __name__ == "__main__":
    unittest.main()
