"""Stdio MCP surface for the offline SDK verbs.

[TARGET, unit decision] The frozen mvctl tool set in `mcp_server.py` is left
untouched: its four tools need a core client and its published tool list is
pinned by tests. `workflow_validate` needs neither a client nor a socket, so it
is served here, under the serial UTF-8 NDJSON framing of the same MCP subset.

A valid document yields `isError` false and a Reply whose `result` is the
Revision. A refused document yields `isError` true and the same Reply record, so
the caller reads `error.code`, `error.reason`, `error.retry_after` and
`error.next_command` instead of a generic tool failure.

[TARGET, unit decision] A call the transport itself cannot accept - an unknown
tool name, arguments outside the closed schema, or a file the reader cannot
accept - is answered with a JSON-RPC error. Request errors leave the session
open, so the next frame is served, but the process status at EOF reports the
worst outcome it delivered: a session that published any refusal, a JSON-RPC
error or a tool result with `isError` true, exits with status 3 instead of 0.
A session whose every request was answered exits 0. A lost reply exits with
status 1, and so does input this server could not read: a descriptor the kernel
rejects is a failed transport, not an empty session. An oversized or
unterminated frame emits `-32700 Invalid frame` and exits with status 2. An
exception no handler anticipated is answered with the closed `-32603` record of
`_REASON_INTERNAL`, and one that escapes the
request loop entirely leaves the same status 1: no exit path prints a
traceback. Missing stdout is a transport failure. Absent stdin acts as EOF
after any explicit input prefix. A failed output stream can be redirected
by the executable to keep its shutdown flush quiet.

[TARGET, unit decision] Every JSON-RPC error, terminal framing refusals
included, carries the three recovery fields of the published `Refusal` in
`error.data`: one fixed `reason` and `retry_after` and `next_command` frozen at
`null`. QUESTIONS.md Q7 freezes both recovery fields when no verified remedy
exists, and an offline verb creates no `run_id` for a `next_command` to
advance, so publishing a command here would assert a remedy this server never
offers. The protocol code stays in `error.code`.

[TARGET, unit decision] `main` is the stdio entry point, so
`python3 -m metaviewer_agents.sdk_mcp_server` serves the tool instead of
exiting silently: the module is its own launcher and needs no client or socket.
A cancellation that arrives before any reply byte is written makes `main`
return `EXIT_INTERRUPTED` to its caller; one that lands inside a partial frame
reports the transport failure below, because bytes a pipe already accepted
cannot be retracted. The session polls stdin and reads it without a worker, so
after cancellation the host can resume reading its own descriptor. A
single-threaded host with a standard binary buffer can hand over bytes already
in that buffer. Shared or custom buffered stdin requires an explicit
`input_prefix` to transfer already-read bytes and select direct descriptor
reads. Reply writes yield under backpressure and end a stalled frame with a
transport failure.
"""

from __future__ import annotations

import asyncio
import copy
from dataclasses import asdict
import io
import json
import os
import signal
import sys
import threading
from typing import Any

from . import workflow_validate
from .mcp_server import (
    MAX_FRAME_BYTES,
    PROTOCOL_VERSION,
    CallToolResult,
    TextContent,
    Tool,
    _bounded_id,
    _decode_frame,
)

__all__ = ["SERVER_NAME", "TOOL_NAMES", "create_server", "main", "serve"]

SERVER_NAME = "metaviewer-sdk"
TOOL_NAMES = ("workflow_validate",)

# Fixed diagnostics; caller input is never echoed back.
_TEXT_INVALID_PARAMS = "Invalid params"
_TEXT_INTERNAL = "Internal error"
_TEXT_OVERSIZE = "Response too large"
_ERR_INVALID_PARAMS = -32602
_ERR_INTERNAL = -32603
# Every JSON-RPC error also carries one fixed `reason` beside the frozen
# recovery fields; no caller text ever reaches it.
_REASON_REQUEST = "the message is not a published JSON-RPC request object"
_REASON_ID = "the request id is outside the published bound"
_REASON_PARAMS = "the call does not match the published method or tool schema"
_REASON_SESSION = "the session has not been initialized"
_REASON_METHOD = "the method is not served by this server"
_REASON_TOOL = "the tool name is not published by this server"
_REASON_ARGUMENTS = "the arguments do not match the published tool schema"
_REASON_DOCUMENT = "the document path cannot be read within the input cap"
_REASON_INTERNAL = "the call failed inside the server without a published refusal"
_REASON_RESULT = "the reply does not fit one frame of the published byte cap"
_REASON_FRAME = "the frame is not one newline-terminated JSON record within the byte cap"
_REASON_PARSE = "the frame is not one strict JSON value"
# The caller closed the reader: the protocol reply has nowhere to go, which the
# stdio contract reports as a nonzero status and never as a traceback.
EXIT_WRITE_FAILED = 1
EXIT_INVALID_FRAME = 2
# The session stayed open for recoverable refusals, but its status reports that
# at least one reply was a refusal rather than a result.
EXIT_REFUSED = 3
# Cancellation stops the session. A partial reply is a transport failure.
EXIT_INTERRUPTED = 130

_TOOL_SCHEMAS = {
    "workflow_validate": {
        "type": "object",
        "properties": {"json_arg": {"type": "string", "minLength": 1}},
        "required": ["json_arg"],
        "additionalProperties": False,
    },
}
_TOOL_DESCRIPTIONS = {
    "workflow_validate": (
        "Validate one vp.workflow/v1 document offline and return a Revision."
    ),
}


class _TransportError(Exception):
    """One closed JSON-RPC failure the transport can report for this call."""

    def __init__(self, code: int, reason: str) -> None:
        super().__init__(code)
        self.code = code
        self.text = _TEXT_INVALID_PARAMS if code == _ERR_INVALID_PARAMS else _TEXT_INTERNAL
        self.reason = reason


def _error(ident: Any, code: int, message: str, reason: str) -> dict:
    """One JSON-RPC error carrying the published recovery fields."""
    return {
        "jsonrpc": "2.0",
        "id": ident,
        "error": {
            "code": code,
            "message": message,
            "data": {
                "reason": reason,
                "retry_after": None,
                "next_command": None,
            },
        },
    }


def _unexpected(message: Any) -> dict:
    """One closed `-32603` record for a failure outside the tool boundary."""
    ident = message.get("id") if isinstance(message, dict) else None
    if not (type(ident) in (str, int) and _bounded_id(ident)):
        ident = None
    return _error(ident, _ERR_INTERNAL, _TEXT_INTERNAL, _REASON_INTERNAL)


def _undeliverable(response: dict, oversized: bool) -> bytes:
    """One closed failure, already framed, for a reply this session cannot send.

    A caller reads one record per request. A result wider than `MAX_FRAME_BYTES`
    or one that cannot be encoded at all is therefore answered with the closed
    `-32603` record of its own cause instead of being dropped: silence here is
    indistinguishable from a crashed session and carries none of the recovery
    fields the published refusal promises.
    """
    ident = response.get("id")
    if not (type(ident) in (str, int) and _bounded_id(ident)):
        ident = None
    if oversized:
        record = _error(ident, _ERR_INTERNAL, _TEXT_OVERSIZE, _REASON_RESULT)
    else:
        record = _error(ident, _ERR_INTERNAL, _TEXT_INTERNAL, _REASON_INTERNAL)
    return json.dumps(record, separators=(",", ":"), allow_nan=False).encode("utf-8") + b"\n"


def _encode(payload: dict) -> str:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _frozen(payload: dict) -> dict | None:
    """Return a JSON round-trip of the record, or None when it cannot be encoded."""
    try:
        return json.loads(_encode(payload))
    except (TypeError, ValueError):
        return None


def _binary_stream(stream: Any) -> Any:
    """The byte stream behind a standard stream, or None when it is absent.

    A descriptor closed before interpreter startup leaves `sys.stdin` or
    `sys.stdout` as `None`; the transport reports the documented status for
    that instead of reading an attribute off nothing.
    """
    if stream is None:
        return None
    buffered = getattr(stream, "buffer", None)
    if buffered is not None:
        return buffered
    return stream if isinstance(stream, (io.BufferedIOBase, io.RawIOBase)) else None


def _is_refusal(response: dict) -> bool:
    """True when one delivered record reports a refusal rather than a result."""
    if "error" in response:
        return True
    result = response.get("result")
    return isinstance(result, dict) and result.get("isError") is True


class Server:
    """Minimal serial MCP server over the offline SDK verbs."""

    def __init__(self) -> None:
        self.name = SERVER_NAME
        self.initialized = False

    async def list_tools(self):
        return [
            Tool(name, _TOOL_DESCRIPTIONS[name], copy.deepcopy(_TOOL_SCHEMAS[name]))
            for name in TOOL_NAMES
        ]

    async def call_tool(self, name, arguments):
        if not isinstance(name, str) or name not in _TOOL_SCHEMAS:
            raise _TransportError(_ERR_INVALID_PARAMS, _REASON_TOOL)
        try:
            validated = workflow_validate.validate_mcp_arguments(arguments)
        except workflow_validate.ArgumentError:
            raise _TransportError(_ERR_INVALID_PARAMS, _REASON_ARGUMENTS) from None
        try:
            payload = await asyncio.to_thread(workflow_validate.call_mcp_tool, validated)
        except workflow_validate.InputError:
            raise _TransportError(_ERR_INVALID_PARAMS, _REASON_DOCUMENT) from None
        except Exception:
            # Every leak keeps its closed local shape, including the families
            # no handler anticipates; the caller never sees a trace.
            raise _TransportError(_ERR_INTERNAL, _REASON_INTERNAL) from None
        frozen = _frozen(payload)
        if frozen is None:
            raise _TransportError(_ERR_INTERNAL, _REASON_INTERNAL)
        return CallToolResult(
            content=[TextContent(type="text", text=_encode(frozen))],
            structuredContent=frozen,
            isError=not frozen.get("ok", False),
        )

    async def handle(self, message: Any):
        if (
            not isinstance(message, dict)
            or message.get("jsonrpc") != "2.0"
            or not isinstance(message.get("method"), str)
            or set(message) - {"jsonrpc", "id", "method", "params"}
            or ("id" in message and type(message["id"]) not in (str, int))
        ):
            return _error(None, -32600, "Invalid Request", _REASON_REQUEST)
        ident = message.get("id")
        if "id" in message and not _bounded_id(ident):
            return _error(None, _ERR_INTERNAL, _TEXT_OVERSIZE, _REASON_ID)
        method = message["method"]
        params = message.get("params", {})
        if not isinstance(params, dict):
            if "id" not in message:
                return None
            return _error(ident, -32602, "Invalid params", _REASON_PARAMS)
        if "id" not in message:
            return None
        if method == "initialize":
            if (
                not isinstance(params.get("protocolVersion"), str)
                or not isinstance(params.get("capabilities"), dict)
                or not isinstance(params.get("clientInfo"), dict)
            ):
                return _error(ident, -32602, "Invalid params", _REASON_PARAMS)
            self.initialized = True
            result = {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {"tools": {}},
                "serverInfo": {"name": self.name, "version": "0.1.0"},
            }
        elif not self.initialized:
            return _error(ident, -32000, "Initialize first", _REASON_SESSION)
        elif method == "ping":
            result = {}
        elif method == "tools/list":
            if params:
                return _error(ident, -32602, "Invalid params", _REASON_PARAMS)
            result = {"tools": [asdict(tool) for tool in await self.list_tools()]}
        elif method == "tools/call":
            if set(params) != {"name", "arguments"} or not isinstance(params["name"], str):
                return _error(ident, -32602, "Invalid params", _REASON_PARAMS)
            try:
                result = asdict(await self.call_tool(params["name"], params["arguments"]))
            except _TransportError as refused:
                return _error(ident, refused.code, refused.text, refused.reason)
        else:
            return _error(ident, -32601, "Method not found", _REASON_METHOD)
        return {"jsonrpc": "2.0", "id": ident, "result": result}


def create_server() -> Server:
    """Build the standard-library server; no client is bound or needed."""
    return Server()


def _ignore_sigint() -> None:
    """Stop a second `SIGINT` from interrupting the cancellation handler."""
    try:
        signal.signal(signal.SIGINT, signal.SIG_IGN)
    except (OSError, ValueError):
        pass


def _sigint_disposition() -> Any:
    """Read the caller's `SIGINT` disposition, or None where it cannot be read."""
    try:
        return signal.getsignal(signal.SIGINT)
    except (OSError, ValueError):
        return None


def _restore_sigint(previous: Any) -> None:
    """Put the caller's `SIGINT` disposition back before returning to it.

    `_ignore_sigint` is a process-wide change, so a host that calls `main()` and
    keeps running would be left unable to interrupt itself or its children if
    the disposition were not restored. Where the disposition cannot be set - off
    the main thread - there is nothing this function could have changed either.
    """
    if previous is None:
        return
    try:
        signal.signal(signal.SIGINT, previous)
    except (OSError, ValueError, TypeError):
        pass


_READER_POLL_SECONDS = 0.02
_FRAME_WRITE_SECONDS = 1.0


def main(*, input_prefix: bytes | None = None) -> int:
    """Serve bounded stdio requests until EOF and return the process exit code.

    A host that has taken bytes off stdin can supply them as `input_prefix`
    before the session borrows the descriptor. The prefix uses the same
    UTF-8 framing, and every frame it carries is bounded and classified exactly
    like one read from the descriptor. Shared buffered stdin must supply the
    prefix explicitly, using empty bytes if the descriptor has all the input.
    The host must flush any pending shared output before handing over stdout.
    A stream this server cannot read is a transport failure; an absent stdin is
    an empty session.
    """
    if input_prefix is not None and not isinstance(input_prefix, bytes):
        return EXIT_WRITE_FAILED
    return _serve(restore_disposition=True, input_prefix=input_prefix)


def _serve(restore_disposition: bool, input_prefix: bytes | None = None) -> int:
    """Run one session and return its status.

    `restore_disposition` is False only for the standalone launcher, which
    leaves through `os._exit` with `SIGINT` ignored: re-arming the default
    disposition there would let a repeated cancel kill the process between the
    return and that exit. Any other caller keeps running, so it gets its own
    `SIGINT` disposition back before it regains control, and the frame reader
    has stopped when the event loop returns.
    """
    previous = _sigint_disposition()
    try:
        reader = _binary_stream(sys.stdin)
        if reader is not None and not isinstance(reader, io.BytesIO):
            try:
                # A closed low descriptor can be reused by event-loop setup.
                os.fstat(reader.fileno())
            except (OSError, ValueError):
                # The reader admits only known in-memory streams here.
                pass
        return asyncio.run(serve(input_prefix, not restore_disposition))
    except KeyboardInterrupt:
        _ignore_sigint()
        return EXIT_INTERRUPTED
    except Exception:
        # No exit path may emit an interpreter trace. A stream failure and a
        # failure no handler anticipated both leave the caller without the reply
        # it was owed, which the stdio contract reports as `EXIT_WRITE_FAILED`.
        return EXIT_WRITE_FAILED
    finally:
        if restore_disposition:
            _restore_sigint(previous)
        # Only the standalone launcher owns the standard streams; an imported
        # caller keeps its own, and with them the output it still has buffered.
        workflow_validate.retire_unusable_stdout(not restore_disposition)


class _ReaderFailure(Exception):
    """The caller's input descriptor cannot be read any further.

    A failed descriptor is not an end of input: reporting it as EOF ended the
    session with status 0 and no output at all, so a caller that handed this
    server a closed stream could not tell a served session from a lost one.
    """


def _exclusive_host_thread() -> bool:
    """Only take a stdio buffer lock when no other Python thread can hold it."""
    return (
        threading.current_thread() is threading.main_thread()
        and threading.active_count() == 1
    )


def _stream_descriptor(stream: Any) -> int | None:
    """The descriptor behind a stream, or None when it has none this can use.

    A stream object the caller already closed raises `ValueError` from
    `fileno`, exactly as a descriptor the kernel refuses raises `OSError`; both
    mean this session cannot move bytes through it, which is a status the
    caller reads, never an exception raised in the caller's own process.
    """
    try:
        return stream.fileno()
    except (OSError, ValueError, AttributeError):
        return None


class _FrameReader:
    """Keep frame bytes in session memory and wait without a background reader."""

    READ_SIZE = 1 << 16

    def __init__(self, stream: Any, input_prefix: bytes | None) -> None:
        self.stream = stream
        self.memory = type(stream) is io.BytesIO or (
            type(stream) is io.BufferedReader and type(stream.raw) is io.BytesIO
        )
        self.descriptor = (
            None if stream is None or self.memory else _stream_descriptor(stream)
        )
        self.pending = bytearray(input_prefix or b"")
        self.use_buffer = (
            input_prefix is None
            and type(stream) is io.BufferedReader
            and type(stream.raw) is io.FileIO
            and _exclusive_host_thread()
        )
        if stream is not None and not self.memory and (
            self.descriptor is None
            or (
                input_prefix is None
                and not self.use_buffer
                and not isinstance(stream, io.RawIOBase)
            )
        ):
            raise _ReaderFailure("input requires a descriptor and an explicit buffer handoff")

    async def readline(self, limit: int) -> bytes:
        await asyncio.sleep(0)
        while len(self.pending) < limit and b"\n" not in self.pending:
            chunk = await self._read(min(self.READ_SIZE, limit - len(self.pending)))
            if not chunk:
                break
            self.pending += chunk
        marker = self.pending.find(b"\n")
        end = marker + 1 if marker >= 0 else len(self.pending)
        end = min(end, limit)
        line = bytes(self.pending[:end])
        del self.pending[:end]
        return line

    async def _read(self, size: int) -> bytes:
        """Return bytes or EOF, yielding to cancellation between polls."""
        if self.stream is None:
            return b""
        if self.memory:
            if type(self.stream) is io.BufferedReader:
                return self.stream.read1(size)
            return self.stream.read(size)
        while True:
            buffered = self._read_now(size, True) if self.use_buffer else None
            if buffered:
                return buffered
            state = workflow_validate.wait_readable(self.descriptor, 0)
            if state is None:
                raise _ReaderFailure("the input descriptor cannot be polled")
            if state:
                chunk = self._read_now(size, False)
                if chunk is not None:
                    return chunk
            await asyncio.sleep(_READER_POLL_SECONDS)

    def _read_now(self, size: int, buffered: bool) -> bytes | None:
        """Read without blocking if another reader took the ready bytes."""
        descriptor = self.descriptor
        was_blocking = os.get_blocking(descriptor)
        try:
            if was_blocking:
                os.set_blocking(descriptor, False)
            if buffered:
                return self.stream.read1(size)
            return os.read(descriptor, size)
        except BlockingIOError:
            return None
        finally:
            if was_blocking:
                os.set_blocking(descriptor, True)


async def _write_frame(writer: Any, descriptor: int | None, payload: bytes) -> bool:
    """Deliver one frame, yielding whenever the pipe fills.

    The deadline bounds a stall, not the whole write: every accepted byte
    restarts it, so a caller that keeps draining receives the whole record
    however slowly it reads, and only an outlet that takes nothing for the
    whole window ends the frame. A bound on total time would truncate a record
    on the wire for a reader that is merely slow, which is the one outcome a
    serial framing contract cannot express.
    """
    if descriptor is None:
        return workflow_validate.write_and_flush(writer, payload)

    pending = memoryview(payload)
    deadline = asyncio.get_running_loop().time() + _FRAME_WRITE_SECONDS
    flush = type(writer) is io.BufferedWriter and type(writer.raw) is io.FileIO
    flush = flush and _exclusive_host_thread()
    try:
        while pending and asyncio.get_running_loop().time() < deadline:
            was_blocking = os.get_blocking(descriptor)
            try:
                if was_blocking:
                    os.set_blocking(descriptor, False)
                if flush:
                    writer.flush()
                    flush = False
                written = os.write(descriptor, pending)
            except BlockingIOError:
                written = 0
            finally:
                if was_blocking:
                    os.set_blocking(descriptor, True)
            if written:
                pending = pending[written:]
                deadline = asyncio.get_running_loop().time() + _FRAME_WRITE_SECONDS
            else:
                await asyncio.sleep(_READER_POLL_SECONDS)
    except (OSError, ValueError):
        return False
    except asyncio.CancelledError:
        if len(pending) == len(payload):
            raise
        return False
    return not pending


async def serve(input_prefix: bytes | None = None, owns_streams: bool = False) -> int:
    """Run bounded stdio requests until EOF; emit protocol responses only.

    The session stays open for a recoverable refusal, and the status at EOF
    reports what it delivered: 0 when every request was answered, `EXIT_REFUSED`
    when any reply was a refusal, `EXIT_WRITE_FAILED` when a reply could not be
    delivered, and `EXIT_INVALID_FRAME` after a terminal framing refusal. A
    missing input stream acts as EOF after the explicit handoff.
    """
    server = create_server()
    if input_prefix is not None and not isinstance(input_prefix, bytes):
        return EXIT_WRITE_FAILED
    reader = _binary_stream(sys.stdin)
    writer = _binary_stream(sys.stdout)
    if writer is None:
        return EXIT_WRITE_FAILED
    writer_descriptor = _stream_descriptor(writer)
    if writer_descriptor is None and not (
        type(writer) is io.BytesIO
        or (type(writer) is io.BufferedWriter and type(writer.raw) is io.BytesIO)
    ):
        return EXIT_WRITE_FAILED
    if reader is None and sys.stdin is not None:
        return EXIT_WRITE_FAILED
    try:
        frames = _FrameReader(reader, input_prefix)
    except _ReaderFailure:
        return EXIT_WRITE_FAILED
    refused = False
    while True:
        raw = await frames.readline(MAX_FRAME_BYTES + 1)
        if not raw:
            return EXIT_REFUSED if refused else 0
        invalid_frame = len(raw) > MAX_FRAME_BYTES or not raw.endswith(b"\n")
        if invalid_frame:
            response = _error(None, -32700, "Invalid frame", _REASON_FRAME)
        else:
            try:
                message = _decode_frame(raw.decode("utf-8"))
            except (UnicodeError, ValueError, RecursionError):
                response = _error(None, -32700, "Parse error", _REASON_PARSE)
            else:
                try:
                    response = await server.handle(message)
                except Exception:
                    # A failure outside the tool boundary is answered the same
                    # way as one inside it: one closed record, session open.
                    response = _unexpected(message)
        if response is not None:
            try:
                output = json.dumps(
                    response, separators=(",", ":"), allow_nan=False
                ).encode("utf-8")
            except (ValueError, TypeError, OverflowError, RecursionError):
                output = b""
            if not output or len(output) + 1 > MAX_FRAME_BYTES:
                # A caller reads one record per request, so a reply this session
                # cannot frame is answered with the closed record of its own
                # cause instead of being dropped into a session that ends
                # silently behind a call that never returned.
                record = _undeliverable(response, len(output) + 1 > MAX_FRAME_BYTES)
                if not await _write_frame(writer, writer_descriptor, record):
                    if owns_streams:
                        workflow_validate.retire_unusable_stdout(True)
                return EXIT_WRITE_FAILED
            if not await _write_frame(writer, writer_descriptor, output + b"\n"):
                if owns_streams:
                    workflow_validate.retire_unusable_stdout(True)
                return EXIT_WRITE_FAILED
            if _is_refusal(response):
                refused = True
        if invalid_frame:
            return EXIT_INVALID_FRAME


if __name__ == "__main__":
    # Keep cancellation teardown quiet, including after a broken output pipe.
    status = _serve(restore_disposition=False)
    if status == EXIT_INTERRUPTED:
        os._exit(status)
    raise SystemExit(status)
