# SPDX-License-Identifier: AGPL-3.0-only
"""Newline-delimited JSON-RPC for local ViewPoint video reconstruction."""

import sys

from . import local
from .refusal import frame_request, refusal
from .wire import MAX_LINE_BYTES, encode, loads


PROTOCOL_VERSION = "2024-11-05"


def error(rid, code, message, api, original, predicate, *, selector=None, frame=None):
    data = refusal(api.catalog, "mcp", original, predicate, code,
                   selector=selector, frame=frame)
    return {"jsonrpc": "2.0", "id": rid, "error": {"code": code, "message": message, "data": data}}


def respond(message, api):
    if (not isinstance(message, dict) or message.get("jsonrpc") != "2.0"
            or not isinstance(message.get("method"), str)
            or "id" in message and type(message["id"]) not in (int, str)):
        return error(None, -32600, "Invalid request", api, message, "valid_mcp_request")
    if "id" not in message:
        return None

    rid, method = message["id"], message["method"]
    params = message.get("params", {})
    def invalid(predicate="valid_mcp_parameters", *, selector=None):
        return error(rid, -32602, "Invalid params", api, message, predicate, selector=selector)

    if not isinstance(params, dict):
        return invalid()
    if method == "initialize":
        if (not isinstance(params.get("protocolVersion"), str)
                or not isinstance(params.get("capabilities"), dict)
                or not isinstance(params.get("clientInfo"), dict)):
            return invalid()
        result = {"protocolVersion": PROTOCOL_VERSION, "capabilities": {"tools": {}},
                  "serverInfo": {"name": "video-rea", "version": api.catalog.envelope["title"].split("/")[-1]}}
    elif method == "tools/list":
        if params:
            return invalid()
        result = {"tools": api.catalog.tools()}
    elif method == "tools/call":
        arguments = params.get("arguments")
        selector = (arguments.get("op") if params.get("name") == api.catalog.tool
                    and isinstance(arguments, dict) else None)
        if (set(params) != {"name", "arguments"} or not isinstance(params["name"], str)
                or not isinstance(arguments, dict)):
            return invalid(selector=selector)
        if params["name"] != api.catalog.tool:
            return error(rid, -32601, "Unknown tool", api, message, "known_mcp_tool")
        args = dict(arguments)
        if not api.catalog.metadata.keys() <= args.keys():
            return invalid("valid_selector_arguments", selector=selector)
        request_id, dry_run = args.pop("request_id"), args.pop("dry_run")
        if not isinstance(args.get("op"), str):
            return invalid("valid_selector_arguments")
        row = api.catalog.rows.get(args["op"])
        if row is None:
            return error(rid, -32601, "Unknown selector", api, message, "known_selector")
        fields = api.catalog.resources[row["args_schema"]]["properties"]
        context = {k: args.pop(k) for k in api.catalog.context_fields if k in args and k not in fields}
        reply = api.handle(api.request(args, request_id, dry_run, context))
        if reply["code"] == "-32602":
            response = invalid("valid_selector_arguments", selector=selector)
            response["error"]["data"]["evidence"]["effective_request_sha256"] = reply["effective_request_sha256"]
            return response
        result = {"isError": not reply["ok"],
                  "content": [{"type": "text", "text": encode(reply).decode("utf-8").rstrip("\n")}]}
    else:
        return error(rid, -32601, "Method not found", api, message, "known_mcp_method")
    return {"jsonrpc": "2.0", "id": rid, "result": result}


def serve(reader, writer, api):
    while raw := reader.readline(MAX_LINE_BYTES + 1):
        bad_frame = len(raw) > MAX_LINE_BYTES or not raw.endswith(b"\n")
        if bad_frame:
            original = frame_request(raw, complete=raw.endswith(b"\n"))
            response = error(None, -32700, "Invalid frame", api, original, "valid_mcp_frame", frame="closed")
        else:
            try:
                message = loads(raw)
            except (ValueError, RecursionError):
                original = frame_request(raw, complete=True)
                response = error(None, -32700, "Parse error", api, original, "valid_mcp_json", frame="open")
            else:
                response = respond(message, api)
        if response is not None:
            writer.write(encode(response))
            writer.flush()
        if bad_frame:
            break


if __name__ == "__main__":
    serve(sys.stdin.buffer, sys.stdout.buffer, local())

