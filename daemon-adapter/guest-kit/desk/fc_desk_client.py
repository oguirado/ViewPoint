"""Host-side client for the Firecracker desk VPD1 bridge (FC_DESK_BRIDGE_PROTOCOL.md).

It verifies every frame (length, RGB24 geometry, SHA-256, incarnation and
generation order) before returning it, and can read the editor text back
from frame pixels with the guest's own glyph table.
"""

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re
import socket
import struct
import time
import zlib

MAGIC = b"VPD1"
HEADER = struct.Struct(">4sBII")
FRAME_HEADER = 88
MAX_REPLY = 4 << 20
MAX_WIDTH, MAX_HEIGHT = 1280, 900
HELLO, FRAME, INPUT, CONTROL, DOCUMENT = 0x01, 0x02, 0x03, 0x04, 0x05
REFUSAL, FATAL = 0x8F, 0x7F
DESK_PORT, CONTROL_PORT = 19002, 19001
NONCE = re.compile(r"[0-9a-f]{64}")
INCARNATION = re.compile(r"[0-9a-f]{32}")
PROPOSAL = re.compile(r"[A-Za-z0-9._-]{1,64}")
KEYS = re.compile(r"[A-Za-z0-9_]+(?:\+[A-Za-z0-9_]+){0,7}")
FONT_SOURCE = Path(__file__).resolve().with_name("desk_font.h")
# Editor geometry, mirrored from desk_init.c.
SCALE, CELL_W, CELL_H, GLYPH_X, GLYPH_Y = 2, 12, 18, 1, 2
TEXT_X, TEXT_Y, COLS, ROWS = 8, 32, 52, 19


class BridgeError(RuntimeError):
    """A protocol, verification or transport failure. The bridge must be dropped."""


class Refused(Exception):
    """A typed, non-fatal guest refusal (vp.fc_desk_refusal/v1)."""

    def __init__(self, reply):
        super().__init__(reply.get("code"))
        self.reply = reply
        self.code = reply.get("code")


@dataclass(frozen=True)
class Frame:
    incarnation: str
    generation: int
    width: int
    height: int
    sha256: str
    pixels: bytes

    def png(self):
        return png_bytes(self.width, self.height, self.pixels)


def require(condition, message):
    if not condition:
        raise BridgeError(message)


def recv_exact(sock, size, deadline):
    data = bytearray()
    while len(data) < size:
        left = deadline - time.monotonic()
        require(left > 0, "bridge deadline expired")
        sock.settimeout(left)
        chunk = sock.recv(min(size - len(data), 1 << 20))
        require(chunk, "bridge closed mid-message")
        data += chunk
    return bytes(data)


def connect_vsock(uds_path, port, deadline):
    """Open a host-initiated Firecracker vsock stream through its Unix socket."""
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        sock.settimeout(max(0.001, deadline - time.monotonic()))
        sock.connect(str(uds_path))
        sock.sendall(f"CONNECT {port}\n".encode())
        line = bytearray()
        while not line.endswith(b"\n"):
            require(len(line) < 32, "vsock acknowledgement too long")
            line += recv_exact(sock, 1, deadline)
        require(re.fullmatch(rb"OK [1-9][0-9]{0,9}\n", bytes(line)) is not None, "vsock CONNECT refused")
        return sock
    except BaseException:
        sock.close()
        raise


def line_exchange(sock, text, deadline):
    """One line of the R7 control protocol on port 19001."""
    require("\n" not in text and len(text) < 256, "invalid control line")
    sock.settimeout(max(0.001, deadline - time.monotonic()))
    sock.sendall(text.encode("ascii") + b"\n")
    line = bytearray()
    while not line.endswith(b"\n"):
        require(len(line) < 256, "control line too long")
        line += recv_exact(sock, 1, deadline)
    reply = line[:-1].decode("ascii")
    require(reply.isprintable(), "non-printable control reply")
    return reply


class DeskBridge:
    """One VPD1 connection bound to a nonce and a desk incarnation."""

    def __init__(self, sock, nonce, incarnation, timeout=10.0):
        require(NONCE.fullmatch(nonce) is not None and INCARNATION.fullmatch(incarnation) is not None,
                "nonce or incarnation is malformed")
        self.sock, self.nonce, self.incarnation, self.timeout = sock, nonce, incarnation, timeout
        self.seq = 0
        self.last_generation = 0
        self.hello = None

    def close(self):
        self.sock.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def call(self, kind, payload=b""):
        self.seq += 1
        deadline = time.monotonic() + self.timeout
        self.sock.settimeout(self.timeout)
        self.sock.sendall(HEADER.pack(MAGIC, kind, self.seq, len(payload)) + payload)
        magic, reply_kind, seq, size = HEADER.unpack(recv_exact(self.sock, HEADER.size, deadline))
        require(magic == MAGIC and size <= MAX_REPLY, "malformed bridge header")
        body = recv_exact(self.sock, size, deadline)
        require(seq == self.seq, "bridge reply sequence differs")
        if reply_kind == FATAL:
            raise BridgeError(f"guest closed the bridge: {self._json(body).get('code')}")
        if reply_kind == REFUSAL:
            reply = self._json(body)
            require(reply.get("schema") == "vp.fc_desk_refusal/v1" and isinstance(reply.get("code"), str)
                    and reply.get("dispatches") == 0 and reply.get("undelivered") is True,
                    "malformed refusal")
            raise Refused(reply)
        require(reply_kind == kind | 0x80, "bridge reply type differs")
        return body

    @staticmethod
    def _json(body):
        try:
            value = json.loads(body.decode("ascii"))
        except (UnicodeError, ValueError) as error:
            raise BridgeError("guest reply is not JSON") from error
        require(isinstance(value, dict), "guest reply is not an object")
        return value

    def greet(self):
        reply = self._json(self.call(HELLO, f"{self.nonce} {self.incarnation}".encode()))
        require(reply.get("schema") == "vp.fc_desk_hello/v1" and reply.get("incarnation") == self.incarnation
                and reply.get("surface_id") == f"fc-desk-{self.incarnation}" and reply.get("format") == "rgb24"
                and reply.get("document") == "note.txt"
                and type(reply.get("width")) is int and 1 <= reply["width"] <= MAX_WIDTH
                and type(reply.get("height")) is int and 1 <= reply["height"] <= MAX_HEIGHT,
                "guest hello differs")
        self.hello = reply
        return reply

    def frame(self):
        require(self.hello is not None, "bridge is not greeted")
        body = self.call(FRAME, self.incarnation.encode())
        require(len(body) >= FRAME_HEADER, "frame header truncated")
        incarnation = body[:32].decode("ascii", errors="replace")
        generation, width, height = struct.unpack(">QII", body[32:48])
        fmt, digest, pixels = body[48:56], body[56:88].hex(), body[88:]
        require(incarnation == self.incarnation, "frame belongs to another incarnation")
        require(fmt == b"rgb24\0\0\0", "frame format is not rgb24")
        require((width, height) == (self.hello["width"], self.hello["height"]), "frame geometry differs")
        require(len(pixels) == width * height * 3, "frame length is not width*height*3")
        require(hashlib.sha256(pixels).hexdigest() == digest, "frame sha256 differs")
        require(generation >= self.last_generation, "frame generation went backwards")
        self.last_generation = generation
        return Frame(incarnation, generation, width, height, digest, pixels)

    def input(self, proposal_id, kind, arg="", incarnation=None):
        """Deliver focus, text or keys with srf-guest-agent semantics."""
        require(PROPOSAL.fullmatch(proposal_id) is not None, "proposal id is malformed")
        if kind == "text":
            require(re.fullmatch(r"[ -~]{1,2000}", arg) is not None, "text is not printable ASCII")
        elif kind == "keys":
            require(KEYS.fullmatch(arg) is not None and len(arg) <= 32, "keys are malformed")
        else:
            require(kind == "focus" and arg == "", "unknown input kind")
        payload = f"{proposal_id}\n{incarnation or self.incarnation}\n{kind}\n{arg}".encode("ascii")
        reply = self._json(self.call(INPUT, payload))
        require(reply.get("schema") == "vp.fc_desk_input_result/v1" and reply.get("proposal_id") == proposal_id
                and reply.get("incarnation") == self.incarnation and reply.get("dispatches") == 1
                and reply.get("focus_verified") is True and reply.get("surface_id") == self.hello["surface_id"]
                and type(reply.get("generation")) is int, "input receipt differs")
        return reply

    def control(self, controller):
        require(controller in ("agent", "human"), "unknown controller")
        reply = self._json(self.call(CONTROL, f"{self.incarnation}\n{controller}".encode()))
        require(reply.get("schema") == "vp.fc_desk_control/v1" and reply.get("controller") == controller
                and reply.get("incarnation") == self.incarnation, "control reply differs")
        return reply

    def document(self):
        """Return (sha256, bytes) of the saved note.txt, or None before the first save."""
        body = self.call(DOCUMENT, self.incarnation.encode())
        require(len(body) >= 1 and body[0] in (0, 1), "document reply malformed")
        if body[0] == 0:
            require(len(body) == 1, "document reply malformed")
            return None
        require(len(body) >= 33, "document reply truncated")
        digest, text = body[1:33].hex(), body[33:]
        require(hashlib.sha256(text).hexdigest() == digest, "document sha256 differs")
        return digest, text


def load_font(source=FONT_SOURCE):
    rows = re.findall(r"\{((?:0x[0-9A-Fa-f]{2},?){7})\}, /\* '(.)' \*/", Path(source).read_text())
    require(len(rows) == 95, "desk font table is incomplete")
    font = {}
    for index, (values, char) in enumerate(rows):
        require(ord(char) == 32 + index, "desk font table order differs")
        font[tuple(int(v, 16) for v in values.rstrip(",").split(","))] = char
    require(len(font) == 95, "desk font glyphs are not distinct")
    return font


def read_text(frame, font=None):
    """Recognize the editor's visible rows from the frame pixels alone."""
    font = font or load_font()
    lines = []
    for row in range(ROWS):
        chars = []
        for col in range(COLS):
            x0, y0 = TEXT_X + col * CELL_W + GLYPH_X, TEXT_Y + row * CELL_H + GLYPH_Y
            bits = []
            for j in range(7):
                value = 0
                for i in range(5):
                    offset = 3 * ((y0 + j * SCALE) * frame.width + x0 + i * SCALE)
                    value = value << 1 | (frame.pixels[offset] < 128)
                bits.append(value)
            chars.append(font.get(tuple(bits), "?"))
        lines.append("".join(chars).rstrip())
    while lines and not lines[-1]:
        lines.pop()
    return lines


def png_bytes(width, height, pixels):
    require(len(pixels) == width * height * 3, "RGB24 length differs")
    raw = b"".join(b"\0" + pixels[y * width * 3:(y + 1) * width * 3] for y in range(height))

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))
