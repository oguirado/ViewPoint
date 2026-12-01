"""Shared normalization, capability policy and dispatch for ViewPoint control lanes."""

from contextlib import closing
from copy import deepcopy
from dataclasses import dataclass, field
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sqlite3
from typing import Callable

from jsonschema import ValidationError


_schemas = Path(__file__).resolve().parents[2] / "schemas"
_spec = importlib.util.spec_from_file_location("vp_control_schema_validation", _schemas / "validation.py")
_validation = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_validation)

REQUEST = "vp.control.req/v1"
REPLY = "vp.control.reply/v1"
CAPABILITY = "vp.capability/v1"
canonical_bytes = _validation.canonical_bytes
validate_contract = _validation.validate_contract


def _resource(identifier):
    return _validation._store().get("urn:" + identifier.replace("/", ":"))


_request_schema = _resource(REQUEST)
_context_fields = set(_request_schema["properties"]["context"]["properties"])
_tools = frozenset(_request_schema["properties"]["op"]["enum"])
_risk_levels = _resource(CAPABILITY)["properties"]["risk_class"]["enum"]
_operator_tools = {"vp_forge_admit", "vp_identity_delete"}
_args_by_tool = {
    rule["if"]["properties"]["op"]["const"]: rule["then"]["properties"]["args"]
    for rule in _request_schema["allOf"]
}


def digest(value):
    return hashlib.sha256(canonical_bytes(value)).hexdigest()


class InvalidRequest(ValueError):
    """A lane error for input that cannot form a frozen control reply."""

    def __init__(self, code):
        super().__init__(str(code))
        self.code = code


@dataclass(frozen=True)
class LaneIdentity:
    """Caller and instance from lane provisioning, supplied outside client input."""

    caller: str
    agent_instance: str


def _normalize(envelope, identity):
    if not isinstance(envelope, dict) or not isinstance(envelope.get("context"), dict):
        raise InvalidRequest(-32602)
    request = deepcopy(envelope)
    request["context"].update(caller=identity.caller, agent_instance=identity.agent_instance)
    tool = request.get("op")
    if isinstance(tool, str) and tool not in _tools:
        raise InvalidRequest(-32601)
    try:
        validate_contract(REQUEST, request)
        args, context = request["args"], request["context"]
        if any(args[name] != context[name]
               for name in {"session_id", "capsule_id"} & args.keys() & context.keys()):
            raise ValueError("Payload and context identify different targets")
        encoded = canonical_bytes(request)
    except ValidationError as exc:
        args = request.get("args")
        selector = args.get("op") if isinstance(args, dict) else None
        if (tuple(exc.absolute_path) == ("args", "op") and isinstance(tool, str)
                and "$ref" in _args_by_tool[tool] and isinstance(selector, str) and selector
                and _resource(f"{tool}.{selector}.args/v1") is None):
            raise InvalidRequest("ARGS_SCHEMA_ABSENT") from exc
        raise InvalidRequest(-32602) from exc
    except (KeyError, TypeError, ValueError) as exc:
        raise InvalidRequest(-32602) from exc
    return json.loads(encoded)


def _flat_args_fields(tool, selector):
    shape = _args_by_tool[tool]
    if "$ref" in shape:
        # The union itself has no properties. Use the frozen operation resource.
        shape = _resource(f"{tool}.{selector}.args/v1") or {}
    return shape.get("properties", {}).keys()


def _from_mcp(tool, params, identity, binding_context):
    if not isinstance(tool, str) or tool not in _tools:
        raise InvalidRequest(-32601)
    if not isinstance(params, dict) or {"caller", "agent_instance", "request", "context"} & params.keys():
        raise InvalidRequest(-32602)
    fields = _flat_args_fields(tool, params.get("op"))
    context = dict(binding_context)
    args = {}
    for key, value in params.items():
        if key in {"request_id", "dry_run"}:
            continue
        if key in _context_fields and key not in fields:
            if key in context and context[key] != value:
                raise InvalidRequest(-32602)
            context[key] = value
        else:
            args[key] = value
    envelope = {"schema": REQUEST, "op": tool, "args": args, "context": context}
    envelope.update({key: params[key] for key in ("request_id", "dry_run") if key in params})
    return _normalize(envelope, identity)


def _operation_row(op, row):
    return {"op": op, **{key: row[key] for key in (
        "supported", "operator_only", "risk_class", "args_schema_sha256",
        "reply_schema_sha256", "binding", "binding_sha256",
    ) if key in row}}


def _has_schema_pair(tool, selector, row):
    if row is None:
        return False
    for field, suffix in (("args_schema", "args"), ("reply_schema", "result")):
        identifier = f"{tool}.{selector}.{suffix}/v1"
        if row.get(field) != identifier:
            return False
        schema = _resource(identifier)
        if schema is None or digest(schema) != row.get(field + "_sha256"):
            return False
    return True


class CapabilityRegistry:
    """Immutable snapshot built from supplied capabilities and the frozen adapter catalog."""

    def __init__(self, entries=()):
        self._adapter_ops = deepcopy(_validation._adapter_rows())
        self._entries = {}
        for entry in entries:
            entry = deepcopy(entry)
            validate_contract(CAPABILITY, entry)
            tool = entry["tool"]
            if tool in self._entries:
                raise ValueError(f"Duplicate capability {tool}")
            if tool in _operator_tools and not entry["operator_only"]:
                raise ValueError(f"{tool} is operator-only")
            if tool == "vp_factory_call" and entry["supported"] and entry["origin"] != "factory":
                raise ValueError("Factory support requires a factory capability")
            policy = self._adapter_ops.get(tool)
            if policy is not None and not entry.get("op_table"):
                raise ValueError(f"{tool} requires an op_table")
            for row in entry.get("op_table", ()):
                self._check_row(tool, row)
            self._entries[tool] = entry
        catalog_path = _schemas / "adapter_ops.json"
        catalog_bytes = catalog_path.read_bytes()
        source = {
            "path": "components/vp-direct/schemas/adapter_ops.json",
            "line_start": 1,
            "line_end": len(catalog_bytes.splitlines()),
            "sha256": hashlib.sha256(catalog_bytes).hexdigest(),
        }
        for tool, policy in self._adapter_ops.items():
            if tool in self._entries:
                continue
            rows = [_operation_row(op, row) for op, row in policy["ops"].items()]
            for row in rows:
                if tool == "vp_factory_call":
                    row["supported"] = False
                self._check_row(tool, row)
            cli = tool.removeprefix("vp_").removesuffix("_call").replace("_", "-")
            entry = {
                "schema": CAPABILITY, "tool": tool, "json_op": tool, "cli": cli,
                "origin": "adapter", "args_schema_sha256": digest(_resource(f"{tool}.args/v1")),
                "ops": [row["op"] for row in rows], "op_table": rows,
                "supported": any(row["supported"] for row in rows),
                "operator_only": all(row["operator_only"] for row in rows),
                "risk_class": max((row["risk_class"] for row in rows), key=_risk_levels.index),
                "route": {"verbs": [], "objects": [], "argv_template": f"mvctl {cli}"},
                "source": [source],
            }
            validate_contract(CAPABILITY, entry)
            self._entries[tool] = entry

    def _check_row(self, tool, row):
        frozen = self._policy(tool, row["op"])
        if frozen is None:
            if row["supported"]:
                raise ValueError("ARGS_SCHEMA_ABSENT")
            return
        if (frozen["operator_only"] and not row["operator_only"]
                or _risk_levels.index(row["risk_class"]) < _risk_levels.index(frozen["risk_class"])):
            raise ValueError(f"Capability weakens frozen policy for {tool}.{row['op']}")
        for key in ("args_schema_sha256", "reply_schema_sha256", "binding"):
            if row[key] != frozen[key]:
                raise ValueError(f"Capability disagrees with frozen {key} for {tool}.{row['op']}")
        binding_sha256 = frozen.get("binding_sha256")
        if (row.get("binding_sha256") != binding_sha256 or
                (binding_sha256 is not None and
                 binding_sha256 != _validation.binding_digest(row["op"], row["binding"]))):
            raise ValueError(f"Capability disagrees with frozen binding digest for {tool}.{row['op']}")
        if binding_sha256 is not None and (row["risk_class"], row["operator_only"]) != (
                frozen["risk_class"], frozen["operator_only"]):
            raise ValueError(f"Capability disagrees with frozen risk or authority for {tool}.{row['op']}")
        if row["supported"] and (not frozen["supported"] or frozen.get("refusal_only")):
            raise ValueError(f"Operation is parked: {tool}.{row['op']}")

    def _policy(self, tool, selector):
        return self._adapter_ops.get(tool, {}).get("ops", {}).get(selector)

    def get(self, tool):
        return deepcopy(self._entries.get(tool))

    def entries(self):
        return [self.get(tool) for tool in sorted(self._entries)]


class RequestStore:
    """Durable request claims shared by all lanes using the provisioned database path."""

    def __init__(self, path):
        self.path = Path(path).resolve()
        try:
            fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            pass
        else:
            os.close(fd)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS requests ("
                       "id TEXT PRIMARY KEY, digest TEXT NOT NULL, reply BLOB)")

    def claim(self, request_id, request_digest):
        """Return None for a new claim, a terminal reply, or a refusal code."""
        with closing(sqlite3.connect(self.path)) as db, db:
            inserted = db.execute(
                "INSERT INTO requests (id, digest) VALUES (?, ?) ON CONFLICT(id) DO NOTHING",
                (request_id, request_digest),
            )
            if inserted.rowcount:
                return None
            saved_digest, reply = db.execute(
                "SELECT digest, reply FROM requests WHERE id = ?", (request_id,),
            ).fetchone()
            if saved_digest != request_digest:
                return "REQUEST_ID_CONFLICT"
            return "UNCERTAIN_OUTCOME" if reply is None else json.loads(reply)

    def complete(self, request_id, request_digest, reply):
        with closing(sqlite3.connect(self.path)) as db, db:
            updated = db.execute(
                "UPDATE requests SET reply = ? WHERE id = ? AND digest = ? AND reply IS NULL",
                (canonical_bytes(reply), request_id, request_digest),
            )
            if updated.rowcount != 1:
                raise RuntimeError("Request claim could not be completed")


@dataclass(frozen=True)
class Outcome:
    ok: bool
    code: str
    result: dict = field(default_factory=dict)
    evidence: tuple = ()
    not_verified: tuple = ()


@dataclass(frozen=True)
class Handler:
    execute: Callable[[dict], Outcome]
    preview: Callable[[dict], Outcome] | None = None


def _reply(request, request_digest, outcome, *, metadata=None):
    response = {
        "schema": REPLY, "request_id": request["request_id"], "op": request["op"],
        "ok": outcome.ok, "code": outcome.code, "result": outcome.result if outcome.ok else {},
        "effective_request_sha256": request_digest, "evidence": list(outcome.evidence),
        "not_verified": list(outcome.not_verified),
    }
    if metadata:
        response.update(metadata)
    validate_contract(REPLY, response)
    return json.loads(canonical_bytes(response))


class Dispatcher:
    """Policy callbacks receive (request, risk_class), and must explicitly allow with True."""

    def __init__(self, registry, requests, *, pace_risk, lease_epoch, tools=(), bindings=()):
        self.registry = registry
        self.requests = requests
        self._gates = (pace_risk, lease_epoch)
        self._tools = dict(tools)
        self._bindings = dict(bindings)

    def dispatch_mcp(self, tool, params, identity, *, binding_context=None):
        return self._dispatch(_from_mcp(tool, params, identity, binding_context or {}))

    def dispatch_cli(self, verb, envelope, identity):
        request = _normalize(envelope, identity)
        entry = self.registry.get(request["op"])
        if entry is None or entry["cli"] != verb:
            raise InvalidRequest(-32601)
        return self._dispatch(request)

    def dispatch_mailbox(self, envelope, identity):
        return self._dispatch(_normalize(envelope, identity))

    def _dispatch(self, request):
        tool = request["op"]
        entry = self.registry.get(tool)
        if entry is None:
            raise InvalidRequest(-32601)
        request_id, request_digest = request["request_id"], digest(request)
        metadata = _validation.factory_reported_model(entry)

        def reply(outcome):
            return _reply(request, request_digest, outcome, metadata=metadata)

        policy, frozen = entry, None
        unavailable = Outcome(False, "HOLD")
        handler = self._tools.get(tool)
        if "op_table" in entry or tool in self.registry._adapter_ops:
            selector = request["args"].get("op")
            frozen = self.registry._policy(tool, selector)
            if not _has_schema_pair(tool, selector, frozen):
                return reply(Outcome(False, "ARGS_SCHEMA_ABSENT"))
            if tool == "vp_factory_call":
                reason = _validation.factory_pending_reason(frozen)
                unavailable = Outcome(False, "FACTORY_BINDING_PENDING",
                                      not_verified=(f"{selector}: {reason}",))
            policy = next((row for row in entry.get("op_table", ()) if row["op"] == selector), None)
            if policy is None:
                if tool == "vp_factory_call":
                    return reply(Outcome(False, "ARGS_SCHEMA_ABSENT"))
                return reply(unavailable)
            binding = policy["binding"]
            handler = None
            if binding["kind"] not in {"none", "factory_pending"}:
                handler = self._bindings.get((binding["kind"], binding["name"]))
        if policy["operator_only"] and request["context"]["caller"] != "operator":
            code = "FORGE_APPROVAL_REQUIRED" if tool == "vp_forge_admit" else "OWNER"
            return reply(Outcome(False, code))
        prior = self.requests.claim(request_id, request_digest)
        if isinstance(prior, dict):
            if tool == "vp_factory_call" and prior["code"] == "HOLD":
                return reply(unavailable)
            if prior["ok"]:
                if not policy["supported"] or handler is None:
                    return reply(unavailable)
                code = self._refusal(self._gates[1], request, policy)
                if code is not None:
                    return reply(Outcome(False, code))
            return prior
        if prior is not None:
            return reply(Outcome(False, prior))
        response = self._execute(request, policy, frozen, handler, reply, unavailable)
        self.requests.complete(request_id, request_digest, response)
        return response

    def _execute(self, request, policy, frozen, handler, reply, unavailable):
        if not policy["supported"] or handler is None:
            return reply(unavailable)
        run = handler.preview if request["dry_run"] else handler.execute
        if run is None:
            return reply(unavailable)
        for gate in self._gates:
            code = self._refusal(gate, request, policy)
            if code is not None:
                return reply(Outcome(False, code))
        try:
            outcome = run(deepcopy(request))
            if frozen is not None and outcome.ok:
                validate_contract(frozen["reply_schema"], outcome.result)
            return reply(outcome)
        except Exception:
            # Once the backend was entered, a missing or invalid result cannot authorize a resend.
            return reply(Outcome(False, "UNCERTAIN_OUTCOME"))

    @staticmethod
    def _refusal(gate, request, policy):
        decision = gate(deepcopy(request), policy["risk_class"])
        if decision is True:
            return None
        return decision if isinstance(decision, str) and decision else "NO_LEASE"
