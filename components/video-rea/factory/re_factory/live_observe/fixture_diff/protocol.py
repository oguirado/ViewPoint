# SPDX-License-Identifier: AGPL-3.0-only
"""Bridge the sealed fixture's byte input and raster output to tagged requests."""

import runpy
import sys
from types import SimpleNamespace


WIDTH, HEIGHT = 160, 96
FRAME_BYTES = WIDTH * HEIGHT * 4
NONCE_BYTES = 16
INITIAL = bytes(NONCE_BYTES + 1)
UNBOUND = b"\xff" * len(INITIAL)


class RasterProtocol:
    def __init__(self, requests, responses):
        self.requests = requests
        self.responses = responses
        self.pending = INITIAL
        self.written = 0

    def read(self, size):
        if size != 1 or self.pending is not None:
            raise ValueError("fixture read before completing its raster")
        request = self.requests.read(len(INITIAL))
        if not request:
            return b""
        if len(request) != len(INITIAL) or request[:-1] == INITIAL[:-1]:
            raise ValueError("invalid raster request")
        self.pending = request
        self.written = 0
        return request[-1:]

    def write(self, data):
        if self.pending is None or self.written + len(data) > FRAME_BYTES:
            # An explicit rejection identifies an unsolicited response even if
            # it arrived before the verifier dispatched the next request.
            self.responses.write(UNBOUND)
            self.responses.flush()
            raise ValueError("fixture raster without a pending request")
        if not data:
            return 0
        if not self.written:
            self.responses.write(self.pending)
        self.responses.write(data)
        self.written += len(data)
        if self.written == FRAME_BYTES:
            self.pending = None
        return len(data)

    def flush(self):
        self.responses.flush()


def main():
    app, *args = sys.argv[1:]
    sys.argv = [app, *args]
    sys.path.insert(0, "/original-deps")
    protocol = RasterProtocol(sys.stdin.buffer, sys.stdout.buffer)
    # Keep the interpreter's real streams available for its own shutdown.
    sys.stdin = sys.stdout = SimpleNamespace(buffer=protocol, flush=protocol.flush)
    runpy.run_path(app, run_name="__main__")


if __name__ == "__main__":
    main()
