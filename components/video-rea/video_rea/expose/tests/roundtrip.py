# SPDX-License-Identifier: AGPL-3.0-only
"""Drive the actual exposure processes and retain both sides of each recovery."""

import argparse
from base64 import b64encode
from hashlib import sha256
import json
import sys
from uuid import uuid4

from video_rea.expose.wire import MAX_LINE_BYTES, digest, encode, loads

from .observer import Assignment, COMPONENT, ORIGINAL, observe, operator_counts, verify_terminal


CLI = [sys.executable, "-B", "-m", "video_rea.expose.cli"]
MCP = [sys.executable, "-B", "-m", "video_rea.expose.mcp"]
CONTRACTS = COMPONENT / "contracts"
KNOWN = "rea.ingest"
UNKNOWN = "rea.unknown"
DEADLINE_MS = 5000
REOPEN = {"jsonrpc": "2.0", "id": "r34-reopen", "method": "tools/list"}
OFFLINE_SELECTOR = "offline_fixture"
LIVE_STATUS = "LIVE_EXECUTION_PARKED"


def require(predicate, message):
    if not predicate:
        raise ValueError(message)


def permitted_action(mode, selector=None):
    if mode == "list":
        return {"argv": [*CLI, "list"], "cwd": str(COMPONENT)}, "catalog_lists_available_selectors"
    if mode == "describe":
        require(selector == KNOWN, "unrecognized fixture selector")
        return ({"argv": [*CLI, "describe", "--", selector], "cwd": str(COMPONENT)},
                "catalog_describes_requested_selector")
    if mode == "reopen":
        return ({"argv": MCP, "cwd": str(COMPONENT), "stdin": encode(REOPEN).decode("ascii")},
                "fresh_stdio_session_lists_tools")
    raise ValueError("unrecognized fixture recovery")


def follow_action(assignment, diagnostic, selector=None):
    expected, predicate = permitted_action(assignment.role, selector)
    action = diagnostic.get("next_action")
    require(action == expected, "forged continuation command")
    retry = {"predicate": predicate, "timeout_ms": DEADLINE_MS, "max_attempts": 1}
    require(diagnostic.get("retry_condition") == retry, "unexpected retry condition")
    stdin = action["stdin"].encode("ascii") if "stdin" in action else None
    observed = observe(assignment, action["argv"], stdin=stdin, timeout=DEADLINE_MS / 1000)
    verify_terminal(observed, assignment)
    return observed, loads(observed.stdout)


def verify_diagnostic(diagnostic, transport, code, original, predicate, table):
    require(diagnostic["producer"] == f"video_rea.expose.{transport}", "unexpected producer")
    require(diagnostic["original_request"] == original, "original request changed")
    require(diagnostic["failed_predicate"] == predicate, "wrong failed predicate")
    evidence = diagnostic["evidence"]
    require(evidence["code"] == code and evidence["original_request_sha256"] == digest(original),
            "refusal evidence does not bind the original request")
    require(evidence["catalog_sha256"] == digest(table), "refusal used a different catalog")
    return evidence


def tool_call(table, args, rid, *, dry_run):
    return {"jsonrpc": "2.0", "id": rid, "method": "tools/call", "params": {
        "name": table["tool"], "arguments": {**args, "dry_run": dry_run, "request_id": rid},
    }}


def call(assignment, transport, table, args, *, dry_run):
    if transport == "cli":
        argv = ["call", args["op"], "--args", encode(args).decode("utf-8").rstrip("\n")]
        if dry_run:
            argv.append("--dry-run")
        observed = observe(assignment, [*CLI, *argv])
        return observed, {"argv": argv}
    original = tool_call(table, args, assignment.identity.request_id, dry_run=dry_run)
    observed = observe(assignment, MCP, stdin=encode(original))
    return observed, original


def exercise_recovery(assignments, transport, table, args, *, known):
    original_assignment, continuation = assignments
    _, step, predicate, _, _ = original_assignment.episode
    observed, original = call(original_assignment, transport, table, args, dry_run=True)
    verify_terminal(observed, original_assignment)
    response = loads(observed.stdout)
    code = -32602 if known else -32601
    if transport == "cli":
        code = str(code)
        require(response["ok"] is False and response["code"] == code, "wrong CLI refusal")
        diagnostic = response["refusal"]
    else:
        require(response["jsonrpc"] == "2.0" and response["id"] == original["id"] and
                response["error"]["code"] == code, "wrong MCP refusal")
        diagnostic = response["error"]["data"]
    evidence = verify_diagnostic(diagnostic, transport, code, original, predicate, table)
    if known:
        row = table["op_table"][KNOWN]
        require(evidence["selector"] == KNOWN and evidence["args_schema"] == row["args_schema"] and
                evidence["args_schema_sha256"] == row["args_schema_sha256"] and
                len(evidence["effective_request_sha256"]) == 64,
                "invalid-argument evidence does not match the pinned selector")
        recovered, catalog = follow_action(continuation, diagnostic, KNOWN)
        require(catalog["op"] == KNOWN and all(catalog[key] == value for key, value in row.items()) and
                catalog["inputSchema"]["properties"]["op"]["const"] == KNOWN and
                catalog["resultSchema"]["title"] == row["reply_schema"], "wrong described catalog entry")
    else:
        recovered, catalog = follow_action(continuation, diagnostic)
        require(catalog == table and args["op"] not in catalog["op_table"], "wrong catalog listing")
    return {"step": step, "original_refusal": response, "catalog_response_sha256": digest(catalog),
            "observations": [observed.receipt(), recovered.receipt()]}, [observed, recovered]


def verify_tool_list(response, table):
    require(response["jsonrpc"] == "2.0" and response["id"] == REOPEN["id"], "wrong reopen response ID")
    tools = response["result"]["tools"]
    require([tool["name"] for tool in tools] == [table["tool"]] and
            set(tools[0]["inputSchema"]["properties"]["op"]["enum"]) == set(table["op_table"]),
            "wrong MCP catalog after reopening")


def exercise_frame(assignments, table, frame, *, closed, trailing=b""):
    original_assignment, continuation = assignments
    _, step, predicate, _, _ = original_assignment.episode
    sent = frame + trailing
    observed = observe(original_assignment, MCP, stdin=sent)
    verify_terminal(observed, original_assignment)
    responses = [loads(line) for line in observed.stdout.splitlines()]
    require(len(responses) == (1 if closed else 2), "invalid frame did not reach a bounded terminal")
    response = responses[0]
    require(response["id"] is None and response["error"]["code"] == -32700, "wrong framing error")
    if not closed:
        verify_tool_list(responses[1], table)
    raw = frame[:MAX_LINE_BYTES + 1]
    original = {"frame_prefix_base64": b64encode(raw[:1024]).decode("ascii"),
                "observed_bytes": len(raw), "observed_sha256": sha256(raw).hexdigest(),
                "complete_frame": raw.endswith(b"\n")}
    diagnostic = response["error"]["data"]
    evidence = verify_diagnostic(diagnostic, "mcp", -32700, original, predicate, table)
    require(response["jsonrpc"] == "2.0" and evidence["max_frame_bytes"] == MAX_LINE_BYTES and
            evidence["newline_required"] is True and
            evidence["session_closed"] is closed, "incorrect framing bounds")
    recovered, listing = follow_action(continuation, diagnostic)
    verify_tool_list(listing, table)
    return {"step": step, "sent_bytes": len(sent), "sent_sha256": sha256(sent).hexdigest(),
            "catalog_response_sha256": digest(listing),
            "original_refusal": response, "observations": [observed.receipt(), recovered.receipt()]}, [
                observed, recovered,
            ]


def exercise_live_refusal(assignment, transport, table, args):
    _, step, _, _, _ = assignment.episode
    observed, original = call(assignment, transport, table, args, dry_run=False)
    verify_terminal(observed, assignment)
    reply = loads(observed.stdout)
    if transport == "mcp":
        require(reply["id"] == original["id"] and reply["result"]["isError"] is True,
                "MCP live request was not refused")
        reply = loads(reply["result"]["content"][0]["text"])
    require(reply["ok"] is False and reply["code"] == "HOLD" and
            reply["result"]["plan"]["op"] == KNOWN and reply["result"]["plan"]["executed"] is False,
            "unexpected live effect or missing parked reply")
    return {"step": step, "original_request": original, "original_refusal": reply,
            "observations": [observed.receipt()]}, [observed]


def prompt_control(assignment):
    # input() emits a real prompt and tries to read the observer's closed stdin.
    script = 'try:\n    input("Supply fixture arguments: ")\nexcept EOFError:\n    raise SystemExit(7)'
    observed = observe(assignment, [sys.executable, "-B", "-c", script])
    kinds = {event["kind"] for event in observed.events}
    counts = operator_counts([observed], assignments=(assignment,))
    require({"prompt", "wait", "exit"} <= kinds and
            {"kind": "exit", "code": 7, "blocked": True} in observed.events and
            counts == {"operator_touches": 1, "operator_owned_steps": 0}, "prompt episode was miscounted")
    return {**counts, "assignment": assignment.receipt(), "observation": observed.receipt()}


def run(*, selector=OFFLINE_SELECTOR):
    require(selector == OFFLINE_SELECTOR, LIVE_STATUS)
    table = loads((CONTRACTS / "vp_rea_call.op_table.json").read_bytes())
    args = loads((CONTRACTS / "tests/examples/vp_rea_call.rea.ingest.args.json").read_bytes())["valid"]
    run_id = str(uuid4())
    assigned = []

    def assign(step, predicate, exit_code, continuation=None):
        episode = (run_id, step, predicate, step, 1)
        group = (Assignment(episode, ORIGINAL, exit_code),)
        if continuation is not None:
            group += (Assignment(episode, continuation, 0),)
        assigned.extend(group)
        return group

    selectors = {}
    for transport, exit_code in (("cli", 1), ("mcp", 0)):
        selectors[transport] = (
            assign(f"{transport}_unknown_selector", "known_selector", exit_code, "list"),
            assign(f"{transport}_invalid_arguments", "valid_selector_arguments", exit_code, "describe"),
            assign(f"{transport}_live_refusal", "live_execution_admitted", exit_code)[0],
        )
    frames = (
        (assign("mcp_oversize_frame", "valid_mcp_frame", 0, "reopen"),
         b" " * (MAX_LINE_BYTES + 1) + b"\n", True, encode(REOPEN)),
        (assign("mcp_unterminated_frame", "valid_mcp_frame", 0, "reopen"), b"{}", True, b""),
        (assign("mcp_malformed_json", "valid_mcp_json", 0, "reopen"),
         b'{"id":1,"id":2}\n', False, encode(REOPEN)),
    )
    assignments = tuple(assigned)
    prompt = Assignment((run_id, "prompt_control", "valid_selector_arguments", "prompt_control", 1),
                        ORIGINAL, 0)
    steps = []
    observations = []

    def collect(outcome):
        step, observed = outcome
        steps.append(step)
        observations.extend(observed)

    for transport, (unknown, invalid, parked) in selectors.items():
        collect(exercise_recovery(unknown, transport, table, dict(args, op=UNKNOWN), known=False))
        collect(exercise_recovery(invalid, transport, table, dict(args, seed=-1), known=True))
        collect(exercise_live_refusal(parked, transport, table, args))
    for group, frame, closed, trailing in frames:
        collect(exercise_frame(group, table, frame, closed=closed, trailing=trailing))
    counts = operator_counts(observations, assignments=assignments)
    require(counts == {"operator_touches": 0, "operator_owned_steps": 0},
            "fixture observations do not establish unattended recovery")
    return {"origin": "fixture", "run_id": run_id, "live_status": LIVE_STATUS,
            "catalog_sha256": digest(table),
            "episode_fields": ["run_id", "step_id", "blocking_predicate_id", "original_request_id", "occurrence"],
            "assignments": [assignment.receipt() for assignment in assignments],
            **counts, "steps": steps, "prompt_control": prompt_control(prompt)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--selector", default=OFFLINE_SELECTOR)
    options = parser.parse_args()
    if options.selector != OFFLINE_SELECTOR:
        parser.error(LIVE_STATUS)
    print(json.dumps(run(selector=options.selector), ensure_ascii=False, indent=2, sort_keys=True))
