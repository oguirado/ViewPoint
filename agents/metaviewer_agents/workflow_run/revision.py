"""Graph validation and the pinned revision of a workflow.

The rules are the specification's "Graph validation and run semantics" table and
the semantic half of ``vp.workflow/v1``: unique node IDs, an acyclic graph, ports
that exist and agree in type, one provider per required input port, consistent
reachability on branch paths, exact runtime input keys and types, and the
approval/checkpoint/edit correlation. A run revalidates the graph it is asked to
execute, so the same function serves the pin and the dispatch.

``workflow validate`` returns the canonical digest as a ``Revision``. Because the
production digest is absent (QUESTIONS.md Q4), this module defines one - see
``canonical.revision_sha256`` - and freezes it with a vector in the test suite.
"""

from __future__ import annotations

from .canonical import (
    CanonicalError,
    is_digest,
    is_id,
    revision_sha256,
)
from .errors import Refusal, refuse

__all__ = [
    "INPUT_TYPES",
    "NODE_KINDS",
    "PORTS",
    "VALUE_TYPES",
    "check_start_inputs",
    "node_kind",
    "node_ports",
    "pin_revision",
    "split_port",
    "validate_graph",
]

# Required inputs and outputs per node kind, each port typed control / text /
# boolean / slot_id / checkpoint_ref. `output.accepts` supplies its value port.
PORTS = {
    "trigger": ({}, {"ready": "control"}),
    "slot-open": ({"start": "control"}, {"slot": "slot_id", "ready": "control"}),
    "agent": ({"start": "control"}, {"answer": "text", "done": "control"}),
    "script": ({"start": "control"}, {"passed": "boolean", "done": "control"}),
    "condition": ({"start": "control", "value": "boolean"}, {"yes": "control", "no": "control"}),
    "approval": ({"start": "control", "slot": "slot_id", "text": "text"},
                 {"approved": "control", "denied": "control"}),
    "checkpoint": ({"start": "control", "slot": "slot_id"},
                   {"checkpoint": "checkpoint_ref", "done": "control"}),
    "computer-use:observe": ({"start": "control", "slot": "slot_id"},
                             {"answer": "text", "done": "control"}),
    "computer-use:verified_edit": ({"start": "control", "slot": "slot_id",
                                    "checkpoint": "checkpoint_ref", "text": "text"},
                                   {"answer": "text", "done": "control"}),
    "output": ({"start": "control"}, {}),
}

NODE_KINDS = ("trigger", "slot-open", "agent", "script", "condition", "approval",
              "checkpoint", "computer-use", "output")

INPUT_TYPES = ("agent_id", "profile_id", "slot_id", "text", "boolean")
VALUE_TYPES = ("text", "boolean", "slot_id", "checkpoint_ref")

# Nodes whose two outcomes are exclusive: an activation holds one of them.
EXCLUSIVE_OUTCOMES = {"condition": {"yes", "no"}, "approval": {"approved", "denied"}}

GRAPH_MEMBERS = ("workflow_id", "baseRevision", "inputs", "defaults", "nodes", "edges")


def node_kind(node) -> str:
    """The port-model key of one node: its kind, or kind and operation."""
    if node.get("kind") == "computer-use":
        return "computer-use:%s" % node.get("operation")
    return str(node.get("kind"))


def node_ports(node):
    """(required inputs, outputs) of one node, each a port -> value type map."""
    if node.get("kind") == "output":
        return {"start": "control", "value": node.get("accepts")}, {}
    return PORTS.get(node_kind(node), ({}, {}))


def split_port(address):
    """Split ``<node_id>.<port>`` at the last dot, as the graph spells it."""
    node_id, _, port = address.rpartition(".")
    return node_id, port


def _closed(violations, where, record, required, optional=(), code="shape"):
    if not isinstance(record, dict):
        violations.append((code, "%s is an object" % where))
        return False
    members = set(record)
    missing = sorted(set(required) - members)
    extra = sorted(members - set(required) - set(optional))
    if missing:
        violations.append((code, "%s is missing %s" % (where, ", ".join(missing))))
    if extra:
        violations.append((code, "%s carries unexpected %s" % (where, ", ".join(extra))))
    return not missing and not extra


def _check_node_shape(violations, node, where):
    if not isinstance(node, dict):
        violations.append(("shape", "%s is an object" % where))
        return
    kind = node.get("kind")
    if kind not in NODE_KINDS:
        violations.append(("shape", "%s.kind %r is not a node kind" % (where, kind)))
        return
    if not is_id(node.get("id")):
        violations.append(("shape", "%s.id is not an Id" % where))
    shapes = {
        "trigger": (("id", "kind", "event"), ()),
        "slot-open": (("id", "kind", "backend", "mode", "slot_id"), ()),
        "agent": (("id", "kind", "instruction"), ()),
        "script": (("id", "kind", "asset_id", "sha256", "args", "target"), ()),
        "condition": (("id", "kind"), ()),
        "approval": (("id", "kind"), ()),
        "checkpoint": (("id", "kind"), ()),
        "computer-use": (("id", "kind", "operation", "fixture_ref"), ()),
        "output": (("id", "kind", "accepts"), ()),
    }
    required, optional = shapes[kind]
    if not _closed(violations, where, node, required, optional):
        return
    if kind == "trigger" and node["event"] != "manual":
        violations.append(("shape", "%s.event is manual" % where))
    if kind == "slot-open":
        if node["backend"] != "vm":
            violations.append(("shape", "%s.backend is vm" % where))
        if node["mode"] != "attach":
            violations.append(("shape", "%s.mode is attach" % where))
        _closed(violations, where + ".slot_id", node["slot_id"], ("input",))
        if isinstance(node.get("slot_id"), dict) and not is_id(node["slot_id"].get("input")):
            violations.append(("shape", "%s.slot_id.input is not an Id" % where))
    if kind == "agent" and (not isinstance(node["instruction"], str) or not node["instruction"]):
        violations.append(("shape", "%s.instruction is a non-empty string" % where))
    if kind == "script":
        if not is_id(node["asset_id"]):
            violations.append(("shape", "%s.asset_id is not an Id" % where))
        if not is_digest(node["sha256"]):
            violations.append(("shape", "%s.sha256 is not a Digest" % where))
        if node["target"] != "run_workspace":
            violations.append(("shape", "%s.target is run_workspace" % where))
        args = node["args"]
        if not isinstance(args, list) or any(not isinstance(item, str) for item in args):
            violations.append(("shape", "%s.args is a list of strings" % where))
    if kind == "computer-use":
        if node["operation"] not in ("observe", "verified_edit"):
            violations.append(("shape", "%s.operation is observe or verified_edit" % where))
        if not is_id(node["fixture_ref"]):
            violations.append(("shape", "%s.fixture_ref is not an Id" % where))
    if kind == "output" and node["accepts"] not in VALUE_TYPES:
        violations.append(("shape", "%s.accepts is not a value type" % where))


def _check_graph_shape(violations, graph):
    if not isinstance(graph, dict):
        violations.append(("shape", "the graph is an object"))
        return False
    if not _closed(violations, "graph", graph, GRAPH_MEMBERS):
        return False
    if not is_id(graph["workflow_id"]):
        violations.append(("shape", "graph.workflow_id is not an Id"))
    if graph["baseRevision"] is not None:
        violations.append(("shape", "graph.baseRevision is null in this slice"))
    declared = graph["inputs"]
    if not isinstance(declared, dict):
        violations.append(("shape", "graph.inputs is an object"))
        declared = {}
    else:
        for name, kind in declared.items():
            # A declared name or type that is not the shape this graph admits is
            # not echoed: an input name can be a profile or a path, and a
            # diagnostic is not the place to publish it.
            if not is_id(name):
                violations.append(("shape", "graph.inputs names an input that is not an Id"))
                continue
            if kind not in INPUT_TYPES:
                violations.append(("shape", "graph.inputs.%s carries a value that is not an input "
                                            "type" % name))
    defaults = graph["defaults"]
    if _closed(violations, "graph.defaults", defaults, ("agent_id", "profile_id")):
        for key in ("agent_id", "profile_id"):
            reference = defaults[key]
            if _closed(violations, "graph.defaults.%s" % key, reference, ("input",)):
                if not is_id(reference["input"]):
                    violations.append(("shape", "graph.defaults.%s.input is not an Id" % key))
    nodes = graph["nodes"]
    if not isinstance(nodes, list) or not nodes:
        violations.append(("shape", "graph.nodes is a non-empty array"))
        return False
    if not isinstance(graph["edges"], list):
        violations.append(("shape", "graph.edges is an array"))
        return False
    for index, node in enumerate(nodes):
        _check_node_shape(violations, node, "graph.nodes.%d" % index)
    seen_edges = set()
    for index, edge in enumerate(graph["edges"]):
        where = "graph.edges.%d" % index
        if not _closed(violations, where, edge, ("from", "to")):
            continue
        for end in ("from", "to"):
            address = edge[end]
            if not isinstance(address, str) or "." not in address:
                violations.append(("shape", "%s.%s is a port address" % (where, end)))
            else:
                node_id, port = split_port(address)
                if not is_id(node_id) or not port:
                    violations.append(("shape", "%s.%s is not `<node_id>.<port>`" % (where, end)))
        pair = (edge.get("from"), edge.get("to"))
        if all(isinstance(item, str) for item in pair):
            if pair in seen_edges:
                violations.append(("shape", "%s repeats an edge" % where))
            seen_edges.add(pair)
    return True


def validate_graph(graph):
    """Return ``[(code, detail)]``; an empty list means the graph may be pinned."""
    violations = []
    if not _check_graph_shape(violations, graph):
        return violations

    # The shape pass reports what is malformed; the semantic pass only reads
    # members it can rely on, so a malformed graph is refused rather than raising.
    declared = graph["inputs"] if isinstance(graph["inputs"], dict) else {}
    defaults = graph["defaults"] if isinstance(graph["defaults"], dict) else {}
    edges = [edge for edge in graph["edges"]
             if isinstance(edge, dict) and isinstance(edge.get("from"), str)
             and isinstance(edge.get("to"), str)]
    nodes = {}
    seen_pins = {}
    for node in graph["nodes"]:
        if not isinstance(node, dict):
            continue
        node_id = node.get("id")
        if not is_id(node_id):
            # The shape pass already reported the identifier; indexing it here
            # would raise rather than return the diagnosis.
            continue
        if node_id in nodes:
            violations.append(("dup-id", "node id %r is declared twice" % (node_id,)))
        nodes[node_id] = node
    for node in graph["nodes"]:
        if not isinstance(node, dict) or node.get("kind") != "script":
            continue
        asset, digest = node.get("asset_id"), node.get("sha256")
        if isinstance(asset, str) and isinstance(digest, str):
            seen_pins.setdefault(asset, set()).add(digest)
    for asset in sorted(seen_pins):
        if len(seen_pins[asset]) > 1:
            violations.append(("asset-pin", "asset %r is pinned to %d digests"
                               % (asset, len(seen_pins[asset]))))

    triggers = [node for node in nodes.values() if node.get("kind") == "trigger"]
    if len(triggers) != 1:
        violations.append(("trigger", "a graph carries exactly one manual trigger, not %d" % len(triggers)))

    providers = {}
    consumers = {}
    adjacency = {node_id: set() for node_id in nodes}
    for edge in edges:
        source_id, source_port = split_port(edge["from"])
        target_id, target_port = split_port(edge["to"])
        if source_id not in nodes:
            violations.append(("unknown-port", "%s names no node %r" % (edge["from"], source_id)))
            continue
        if target_id not in nodes:
            violations.append(("unknown-port", "%s names no node %r" % (edge["to"], target_id)))
            continue
        outputs = node_ports(nodes[source_id])[1]
        inputs = node_ports(nodes[target_id])[0]
        if source_port not in outputs:
            violations.append(("unknown-port", "%s: %s has no output %r" % (edge["from"], source_id, source_port)))
        if target_port not in inputs:
            violations.append(("unknown-port", "%s: %s has no input %r" % (edge["to"], target_id, target_port)))
        if source_port in outputs and target_port in inputs and outputs[source_port] != inputs[target_port]:
            violations.append(("type-mismatch", "%s carries %s, %s wants %s"
                               % (edge["from"], outputs[source_port], edge["to"], inputs[target_port])))
        providers.setdefault((target_id, target_port), []).append((source_id, source_port))
        consumers.setdefault((source_id, source_port), []).append(target_id)
        adjacency[source_id].add(target_id)

    # One provider per required input port, no port left unprovided.
    for node_id, node in nodes.items():
        for port in node_ports(node)[0]:
            found = providers.get((node_id, port), [])
            if not found:
                violations.append(("missing-provider", "%s.%s has no provider" % (node_id, port)))
            elif len(found) > 1:
                detail = ", ".join("%s.%s" % pair for pair in found)
                violations.append(("multi-provider", "%s.%s is fed by %s" % (node_id, port, detail)))

    def provider(node_id, port):
        found = providers.get((node_id, port), [])
        return found[0] if len(found) == 1 else None

    # Acyclic: a cycle is an activation that would schedule itself.
    colour = {node_id: 0 for node_id in nodes}

    def visit(node_id, stack):
        colour[node_id] = 1
        for follower in sorted(adjacency[node_id]):
            if colour[follower] == 1:
                violations.append(("cycle", "cycle through %s" % " -> ".join(stack + [follower])))
            elif colour[follower] == 0:
                visit(follower, stack + [follower])
        colour[node_id] = 2

    for trigger in triggers:
        if colour[trigger["id"]] == 0:
            visit(trigger["id"], [trigger["id"]])

    if triggers:
        reached = set()
        frontier = [trigger["id"] for trigger in triggers]
        while frontier:
            current = frontier.pop()
            if current in reached:
                continue
            reached.add(current)
            frontier.extend(adjacency[current])
        for node_id in nodes:
            if node_id not in reached:
                violations.append(("unreachable", "%s is not reachable from the trigger" % node_id))

    def downstream(node_id, port):
        seen = set()
        frontier = list(consumers.get((node_id, port), []))
        while frontier:
            current = frontier.pop()
            if current in seen:
                continue
            seen.add(current)
            frontier.extend(adjacency[current])
        return seen

    # A node on both outcomes of one condition or approval is scheduled under two
    # activations that cannot both hold.
    for node_id, node in nodes.items():
        exclusive = EXCLUSIVE_OUTCOMES.get(node.get("kind"))
        if not exclusive:
            continue
        first, second = sorted(exclusive)
        overlap = downstream(node_id, first) & downstream(node_id, second)
        if overlap:
            violations.append(("branch", "%s sit on both the %s and the %s branch of %s"
                               % (sorted(overlap), first, second, node_id)))

    # Outcome requirements travel with a control edge and with the data a
    # provider produces: a node gated on `denied` may not consume a value that
    # only exists under `approved`.
    requirements = {node_id: frozenset() for node_id in nodes}
    for _ in range(len(nodes) + 1):
        changed = False
        for node_id, node in nodes.items():
            needed = set()
            for port, wanted in node_ports(node)[0].items():
                if wanted != "control":
                    continue
                found = providers.get((node_id, port), [])
                if len(found) != 1 or found[0][0] not in nodes:
                    continue
                source_id, source_port = found[0]
                needed |= requirements[source_id]
                if source_port in EXCLUSIVE_OUTCOMES.get(nodes[source_id].get("kind"), ()):
                    needed.add((source_id, source_port))
            if not needed <= requirements[node_id]:
                requirements[node_id] = frozenset(needed)
                changed = True
        if not changed:
            break

    def implied_values(literals):
        values = {}
        for owner, port in sorted(literals):
            node = nodes.get(owner)
            if node is None or node.get("kind") != "condition" or port not in ("yes", "no"):
                continue
            source = provider(owner, "value")
            if source is None:
                continue
            values.setdefault(source, set()).add(port == "yes")
        return {source: held for source, held in values.items() if len(held) > 1}

    def contradiction(literals):
        held = {}
        for owner, port in literals:
            held.setdefault(owner, set()).add(port)
        for owner in sorted(held):
            ports = held[owner]
            outcomes = EXCLUSIVE_OUTCOMES.get(nodes.get(owner, {}).get("kind"))
            if outcomes and len(ports & outcomes) > 1:
                first, second = sorted(ports & outcomes)
                return "%s.%s and %s.%s" % (owner, first, owner, second)
        for source_id, source_port in sorted(implied_values(literals)):
            return "%s.%s both true and false" % (source_id, source_port)
        return None

    for node_id in nodes:
        clash = contradiction(requirements[node_id])
        if clash:
            violations.append(("impossible-join", "activating %s would need %s" % (node_id, clash)))

    for node_id, node in nodes.items():
        for port, wanted in node_ports(node)[0].items():
            if wanted == "control":
                continue
            found = providers.get((node_id, port), [])
            if len(found) != 1 or found[0][0] not in nodes:
                continue
            source_id, source_port = found[0]
            needed = set(requirements[node_id]) | set(requirements[source_id])
            if source_port in EXCLUSIVE_OUTCOMES.get(nodes[source_id].get("kind"), ()):
                needed.add((source_id, source_port))
            clash = contradiction(needed)
            if clash:
                violations.append(("impossible-join",
                                   "%s.%s is produced under %s.%s, but the same activation would need %s"
                                   % (node_id, port, source_id, source_port, clash)))

    # Every checkpoint persists a receipt for work an approval authorized.
    for node_id, node in nodes.items():
        if node.get("kind") != "checkpoint":
            continue
        start = provider(node_id, "start")
        if start is None:
            continue
        source = nodes.get(start[0]) or {}
        if source.get("kind") != "approval" or start[1] != "approved":
            violations.append(("checkpoint-start",
                               "checkpoint %s starts from %s.%s, not from an approval.approved"
                               % (node_id, start[0], start[1])))
            continue
        approved_slot = provider(source["id"], "slot")
        checkpoint_slot = provider(node_id, "slot")
        if approved_slot != checkpoint_slot:
            shown = "%s.%s" % checkpoint_slot if checkpoint_slot else "no provider"
            wanted = "%s.%s" % approved_slot if approved_slot else "no provider"
            violations.append(("checkpoint-slot",
                               "checkpoint %s is slotted from %s, while the approval %s it starts from is slotted from %s"
                               % (node_id, shown, source["id"], wanted)))

    # Declared-input references.
    for node_id, node in nodes.items():
        if node.get("kind") != "slot-open":
            continue
        slot = node.get("slot_id")
        name = slot.get("input") if isinstance(slot, dict) else None
        if not is_id(name):
            violations.append(("input-ref", "%s.slot_id names a declared slot_id input" % node_id))
            continue
        if declared.get(name) != "slot_id":
            violations.append(("input-ref",
                               "%s.slot_id names %s, which is not a declared slot_id input"
                               % (node_id, name)))
    for key, wanted in (("agent_id", "agent_id"), ("profile_id", "profile_id")):
        reference = defaults.get(key)
        if not isinstance(reference, dict):
            violations.append(("input-ref", "defaults.%s is missing" % key))
        elif not is_id(reference.get("input")):
            violations.append(("input-ref",
                               "defaults.%s.input is not an Id, so it names no declared %s input"
                               % (key, wanted)))
        elif declared.get(reference.get("input")) != wanted:
            violations.append(("input-ref",
                               "defaults.%s.input names no declared %s input" % (key, wanted)))

    # Every slot port comes from a slot-open borrow: a graph cannot manufacture a
    # grant or substitute a desk.
    for node_id, node in nodes.items():
        if "slot" not in node_ports(node)[0]:
            continue
        found = provider(node_id, "slot")
        if found is None:
            continue
        source = nodes.get(found[0]) or {}
        if source.get("kind") != "slot-open" or found[1] != "slot":
            violations.append(("slot-source", "%s.slot is fed by %s.%s, not by a slot-open borrow"
                               % (node_id, found[0], found[1])))

    # The approved edit binds the same slot, text source and checkpoint, and one
    # approval authorizes exactly one edit.
    edits_per_approval = {}
    for node_id, node in nodes.items():
        if node.get("kind") != "computer-use" or node.get("operation") != "verified_edit":
            continue
        checkpoint = provider(node_id, "checkpoint")
        if checkpoint is None:
            continue
        checkpoint_node = nodes.get(checkpoint[0]) or {}
        if checkpoint_node.get("kind") != "checkpoint" or checkpoint[1] != "checkpoint":
            violations.append(("approval-correlation",
                               "%s.checkpoint is fed by %s.%s, not by a checkpoint result"
                               % (node_id, checkpoint[0], checkpoint[1])))
            continue
        edit_start = provider(node_id, "start")
        if edit_start != (checkpoint_node["id"], "done"):
            shown = "%s.%s" % edit_start if edit_start else "no provider"
            violations.append(("edit-start", "%s.start is fed by %s, not by %s.done"
                               % (node_id, shown, checkpoint_node["id"])))
        start = provider(checkpoint_node["id"], "start")
        if start is None or start[1] != "approved" or (nodes.get(start[0]) or {}).get("kind") != "approval":
            violations.append(("approval-correlation",
                               "checkpoint %s does not start from an approved approval" % checkpoint_node["id"]))
            continue
        approval = nodes[start[0]]
        edits_per_approval.setdefault(approval["id"], []).append(node_id)
        if provider(approval["id"], "text") != provider(node_id, "text"):
            violations.append(("text-source", "%s.text and %s.text come from different sources"
                               % (approval["id"], node_id)))
        slot_sources = {provider(approval["id"], "slot"), provider(checkpoint_node["id"], "slot"),
                        provider(node_id, "slot")}
        if len(slot_sources) != 1:
            violations.append(("approval-correlation",
                               "approval, checkpoint and edit of %s do not share one slot source" % node_id))

    for approval_id, edits in edits_per_approval.items():
        if len(edits) != 1:
            violations.append(("approval-correlation",
                               "approval %s authorizes %d edits: %s" % (approval_id, len(edits), edits)))
    for node_id, node in nodes.items():
        if node.get("kind") == "approval" and node_id not in edits_per_approval:
            violations.append(("approval-correlation", "approval %s authorizes no edit" % node_id))

    return violations


def pin_revision(graph):
    """Validate a graph and return its ``Revision``; refuse when it is invalid.

    ``workflow run`` revalidates before it persists the revision, so the same
    call decides both operations rather than trusting an earlier validation.
    """
    violations = validate_graph(graph)
    if violations:
        code, detail = violations[0]
        raise Refusal("INVALID_GRAPH", "%d defect(s); first %s: %s" % (len(violations), code, detail))
    try:
        digest = revision_sha256(graph)
    except CanonicalError as exc:
        raise Refusal("INVALID_GRAPH", "the graph has no canonical form: %s" % exc) from None
    return {"workflow_id": graph["workflow_id"], "revision_sha256": digest}


# Declared InputType -> the JSON type `StartRun.inputs` must carry for it.
RUN_VALUE_TYPES = {
    "agent_id": str,
    "profile_id": str,
    "slot_id": str,
    "text": str,
    "boolean": bool,
}

# The Id-typed inputs must also be able to name something (QUESTIONS.md Q4, Q6).
ID_TYPED_INPUTS = {"agent_id", "profile_id", "slot_id"}


def check_start_inputs(graph, inputs):
    """Refuse a run whose pinned inputs are not exactly the declared key set.

    Exact keys, no undeclared key, the JSON type each declared input admits, and
    the ``Id`` syntax of the reference types: the graph pins the shape of its
    inputs, so a run that carries another set is not the run the revision names.
    """
    if not isinstance(inputs, dict):
        refuse("INVALID_GRAPH", "StartRun.inputs is an object keyed by declared input")
    declared = graph.get("inputs")
    if not isinstance(declared, dict) or not all(isinstance(kind, str) for kind in declared.values()):
        refuse("INVALID_GRAPH", "the pinned graph declares its inputs before a run pins them")
    missing = len(set(declared) - set(inputs))
    extra = len(set(inputs) - set(declared))
    # A member count, not the members: a key of the supplied object can be a
    # profile path or a slot name, and a public diagnostic is not the place to
    # publish private input. Only a *declared* name is ever repeated, because the
    # graph the run pinned is the one that declared it.
    #
    # The counts are taken without ordering the key sets. A supplied object is
    # any dict: its keys need not be comparable with each other or with the
    # declared ones, and sorting them would raise the interpreter's own TypeError
    # from inside a check whose whole job is to refuse that object typed.
    if missing:
        refuse("INVALID_GRAPH",
               "inputs are missing %d declared member(s); StartRun.inputs is exactly the declared "
               "key set" % missing)
    if extra:
        refuse("INVALID_GRAPH",
               "inputs carry %d undeclared member(s); StartRun.inputs is exactly the declared "
               "key set" % extra)
    for position, (name, kind) in enumerate(declared.items()):
        value = inputs[name]
        shown = name if is_id(name) else "graph.inputs[%d]" % position
        wanted = RUN_VALUE_TYPES.get(kind)
        if wanted is None:
            refuse("INVALID_GRAPH", "input %s is declared with an input type" % shown)
        if wanted is bool:
            if type(value) is not bool:
                refuse("INVALID_GRAPH", "input %s is a boolean" % shown)
            continue
        if not isinstance(value, str):
            refuse("INVALID_GRAPH", "input %s is a string" % shown)
        if kind in ID_TYPED_INPUTS and not is_id(value):
            # The supplied value is not echoed: a profile path or a slot name is
            # private input, and the refusal names the field and the type only.
            refuse("INVALID_GRAPH", "input %s is an Id" % shown)
    return dict(inputs)
