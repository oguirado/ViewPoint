"""F2-3A: Firecracker desk guest renderer and VPD1 frame-and-input bridge.

The guest source is compiled for the host with -DFC_DESK_HOST_TEST, so these
tests drive the real guest protocol code over Unix sockets. The AArch64
static build and its initrd are checked for reproducibility. The live
Firecracker boot is fc_desk_live.py.
"""

import hashlib
import importlib.util
import os
from pathlib import Path
import secrets
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import zlib

KIT = Path(os.environ.get("LIVE_KIT_ROOT", Path(__file__).resolve().parents[1]))
DESK = KIT / "desk"
SOURCE = DESK / "desk_init.c"


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class DeskTestCase(unittest.TestCase):
    def setUp(self):
        for path in (SOURCE, DESK / "desk_font.h", DESK / "fc_desk_client.py", DESK / "fc_desk_live.py",
                     DESK / "FC_DESK_BRIDGE_PROTOCOL.md"):
            self.assertTrue(path.is_file(), f"required desk source missing: {path.name}")
        self.client = load("fc_desk_client_under_test", DESK / "fc_desk_client.py")


class GuestProcess:
    """The host build of desk_init.c, listening on two private Unix sockets."""

    def __init__(self, root):
        self.root = root
        self.binary = root / "fc-desk-host"
        subprocess.run(["gcc", "-std=c17", "-O2", "-Wall", "-Wextra", "-Werror", "-DFC_DESK_HOST_TEST",
                        str(SOURCE), "-o", str(self.binary)], check=True, timeout=120)
        self.nonce, self.incarnation = secrets.token_hex(32), secrets.token_hex(16)
        self.ctl, self.desk, self.note = root / "ctl.sock", root / "desk.sock", root / "note.txt"
        self.process = subprocess.Popen([str(self.binary), str(self.ctl), str(self.desk), self.nonce,
                                         self.incarnation, str(self.note)], stdout=subprocess.PIPE)
        assert self.process.stdout.readline() == b"READY\n"

    def connect(self, path):
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.settimeout(5)
        sock.connect(str(path))
        return sock

    def close(self):
        if self.process.poll() is None:
            self.process.kill()
        self.process.wait(timeout=5)
        self.process.stdout.close()


class GuestProtocolTest(DeskTestCase):
    def setUp(self):
        super().setUp()
        self.tmp = Path(tempfile.mkdtemp(prefix="fc-desk-test-"))
        self.guest = GuestProcess(self.tmp)

    def tearDown(self):
        self.guest.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def bridge(self):
        bridge = self.client.DeskBridge(self.guest.connect(self.guest.desk), self.guest.nonce, self.guest.incarnation)
        bridge.greet()
        return bridge

    def test_frames_are_verified_rgb24_bound_to_the_incarnation(self):
        with self.bridge() as bridge:
            self.assertEqual((bridge.hello["width"], bridge.hello["height"]), (640, 400))
            frame = bridge.frame()
            self.assertEqual(len(frame.pixels), 640 * 400 * 3)
            self.assertEqual(hashlib.sha256(frame.pixels).hexdigest(), frame.sha256)
            self.assertEqual(frame.incarnation, self.guest.incarnation)
            self.assertEqual(self.client.read_text(frame), [])
            again = bridge.frame()
            self.assertEqual((again.sha256, again.generation), (frame.sha256, frame.generation))

    def test_typed_text_and_keys_change_the_editor_as_seen_in_a_later_frame(self):
        with self.bridge() as bridge:
            before = bridge.frame()
            receipt = bridge.input("p1", "text", "ATALAYA FIRECRACKER")
            self.assertEqual((receipt["dispatches"], receipt["focus_verified"]), (1, True))
            self.assertEqual(receipt["surface_id"], f"fc-desk-{self.guest.incarnation}")
            bridge.input("p2", "keys", "Return")
            bridge.input("p3", "text", "line 2 ~!@#")
            bridge.input("p4", "keys", "BackSpace")
            bridge.input("p5", "keys", "shift+z")
            after = bridge.frame()
            self.assertNotEqual(after.sha256, before.sha256)
            self.assertGreater(after.generation, before.generation)
            self.assertEqual(self.client.read_text(after), ["ATALAYA FIRECRACKER", "line 2 ~!@Z"])

    def test_save_chord_exports_note_txt(self):
        with self.bridge() as bridge:
            self.assertIsNone(bridge.document())
            bridge.input("p1", "text", "SAVE ME")
            bridge.input("p2", "keys", "ctrl+s")
            digest, text = bridge.document()
            self.assertEqual(text, b"SAVE ME")
            self.assertEqual(self.guest.note.read_bytes(), b"SAVE ME")
            self.assertEqual(digest, hashlib.sha256(b"SAVE ME").hexdigest())

    def test_replay_returns_the_original_receipt_and_conflicts_refuse(self):
        with self.bridge() as bridge:
            first = bridge.input("p1", "text", "ONCE")
            frame = bridge.frame()
            self.assertEqual(bridge.input("p1", "text", "ONCE"), first)
            self.assertEqual(bridge.frame().sha256, frame.sha256)
            with self.assertRaises(self.client.Refused) as refused:
                bridge.input("p1", "text", "TWICE")
            self.assertEqual(refused.exception.code, "REQUEST_ID_CONFLICT")
            self.assertEqual(self.client.read_text(bridge.frame()), ["ONCE"])

    def test_stale_incarnation_refuses_without_delivery(self):
        with self.bridge() as bridge:
            frame = bridge.frame()
            with self.assertRaises(self.client.Refused) as refused:
                bridge.input("p1", "text", "STALE", incarnation="0" * 32)
            self.assertEqual(refused.exception.code, "DESK_REPLACED")
            self.assertTrue(refused.exception.reply["undelivered"])
            self.assertEqual(bridge.frame().sha256, frame.sha256)
            bridge.incarnation = "0" * 32
            with self.assertRaises(self.client.Refused) as stale_frame:
                bridge.frame()
            self.assertEqual(stale_frame.exception.code, "DESK_REPLACED")

    def test_human_control_revokes_agent_input_until_released(self):
        with self.bridge() as bridge:
            bridge.input("p1", "text", "MINE")
            bridge.control("human")
            held = bridge.frame()
            with self.assertRaises(self.client.Refused) as refused:
                bridge.input("p2", "text", "REJECTED")
            self.assertEqual(refused.exception.code, "CONTROL_REVOKED")
            self.assertEqual(self.client.read_text(bridge.frame()), ["MINE"])
            self.assertEqual(bridge.frame().sha256, held.sha256)
            bridge.control("agent")
            bridge.input("p3", "text", " AFTER")
            self.assertEqual(self.client.read_text(bridge.frame()), ["MINE AFTER"])

    def test_unsupported_keys_and_text_are_policy_denied(self):
        with self.bridge() as bridge:
            frame = bridge.frame()
            for kind, arg in (("keys", "ctrl+q"), ("keys", "alt+F4"), ("keys", "a+b")):
                with self.assertRaises(self.client.Refused) as refused:
                    bridge.input("px", kind, arg)
                self.assertEqual(refused.exception.code, "policy_denied")
            payload = b"p\n" + self.guest.incarnation.encode() + b"\ntext\n\x01AB"
            bridge.sock.sendall(struct.pack(">4sBII", b"VPD1", 3, 99, len(payload)) + payload)
            raw = bridge.sock.recv(13)
            self.assertEqual(raw[4], 0x8F)
            bridge.sock.recv(struct.unpack(">I", raw[9:13])[0])
            self.assertEqual(bridge.frame().sha256, frame.sha256)

    def test_hello_must_carry_the_boot_nonce_and_incarnation(self):
        bridge = self.client.DeskBridge(self.guest.connect(self.guest.desk), "f" * 64, self.guest.incarnation)
        with bridge, self.assertRaisesRegex(self.client.BridgeError, "HELLO_REQUIRED"):
            bridge.greet()
        sock = self.guest.connect(self.guest.desk)
        with sock:
            sock.sendall(struct.pack(">4sBII", b"VPD1", 2, 1, 32) + self.guest.incarnation.encode())
            self.assertEqual(sock.recv(13)[4], 0x7F)
        sock = self.guest.connect(self.guest.desk)
        with sock:
            sock.sendall(b"XXXX" + bytes(9))
            self.assertEqual(sock.recv(13)[4], 0x7F)

    def test_control_port_keeps_r7_lines_and_stop_ends_the_guest(self):
        with self.guest.connect(self.guest.ctl) as ctl:
            deadline = time.monotonic() + 5
            nonce = self.guest.nonce
            self.assertEqual(self.client.line_exchange(ctl, f"HELLO {nonce}", deadline), f"HELLO {nonce}")
            self.assertEqual(self.client.line_exchange(ctl, f"PING {nonce}", deadline), f"PONG {nonce}")
            self.assertEqual(self.client.line_exchange(ctl, f"DESK {nonce}", deadline),
                             f"DESK {nonce} {self.guest.incarnation} ready 640x400 rgb24 19002")
            self.assertEqual(self.client.line_exchange(ctl, f"STOP {nonce}", deadline), f"STOPPING {nonce}")
        self.assertEqual(self.guest.process.wait(timeout=5), 0)


class FakeGuest(threading.Thread):
    """Replies with a scripted body to exercise client-side verification."""

    def __init__(self, sock, replies):
        super().__init__(daemon=True)
        self.sock, self.replies = sock, replies

    def run(self):
        for kind, body in self.replies:
            head = self.sock.recv(13)
            size = struct.unpack(">I", head[9:13])[0]
            if size:
                self.sock.recv(size)
            self.sock.sendall(struct.pack(">4sBII", b"VPD1", kind, struct.unpack(">I", head[5:9])[0], len(body)) + body)


class ClientVerificationTest(DeskTestCase):
    def frame_body(self, incarnation, pixels, digest=None, width=2, height=2, generation=1):
        digest = digest or hashlib.sha256(pixels).digest()
        return (incarnation.encode() + struct.pack(">QII", generation, width, height) + b"rgb24\0\0\0"
                + digest + pixels)

    def run_frame(self, body):
        inc = "a" * 32
        hello = (b'{"schema":"vp.fc_desk_hello/v1","incarnation":"' + inc.encode() + b'","surface_id":"fc-desk-'
                 + inc.encode() + b'","width":2,"height":2,"format":"rgb24","editor":"vp-fc-note",'
                 b'"document":"note.txt","generation":1}')
        left, right = socket.socketpair()
        guest = FakeGuest(right, [(0x81, hello), (0x82, body)])
        guest.start()
        with left, right:
            bridge = self.client.DeskBridge(left, "b" * 64, inc, timeout=3)
            bridge.greet()
            return bridge.frame()

    def test_valid_frame_is_accepted(self):
        frame = self.run_frame(self.frame_body("a" * 32, bytes(12)))
        self.assertEqual(frame.sha256, hashlib.sha256(bytes(12)).hexdigest())

    def test_corrupt_foreign_or_mis_sized_frames_are_rejected(self):
        pixels = bytes(range(12))
        for body, message in (
            (self.frame_body("a" * 32, pixels, digest=bytes(32)), "sha256"),
            (self.frame_body("c" * 32, pixels), "incarnation"),
            (self.frame_body("a" * 32, pixels[:9]), "width\\*height\\*3"),
            (self.frame_body("a" * 32, pixels, width=3), "geometry"),
        ):
            with self.subTest(message=message), self.assertRaisesRegex(self.client.BridgeError, message):
                self.run_frame(body)

    def test_png_encodes_the_rgb24_frame(self):
        pixels = bytes([255, 0, 0, 0, 255, 0, 0, 0, 255, 9, 9, 9])
        png = self.client.png_bytes(2, 2, pixels)
        self.assertEqual(png[:8], b"\x89PNG\r\n\x1a\n")
        idat = png[png.index(b"IDAT") + 4:png.index(b"IEND") - 8]
        self.assertEqual(zlib.decompress(idat), b"\0" + pixels[:6] + b"\0" + pixels[6:])

    def test_font_glyphs_are_distinct(self):
        self.assertEqual(len(self.client.load_font()), 95)


class StaticGuestTest(DeskTestCase):
    def test_static_aarch64_guest_and_initrd_are_reproducible(self):
        harness = load("fc_desk_test_harness", KIT / "mc04-runtime/arm_harness.py")
        with tempfile.TemporaryDirectory(prefix="fc-desk-build-") as root:
            images = []
            for name in ("a", "b"):
                target = Path(root) / name
                subprocess.run(["aarch64-linux-gnu-gcc", "-std=c17", "-Os", "-Wall", "-Wextra", "-Werror", "-static",
                                "-no-pie", "-Wl,--build-id=none", "-s", str(SOURCE), "-o", str(target)],
                               check=True, timeout=120)
                images.append(target.read_bytes())
            self.assertEqual(images[0], images[1])
            harness.elf64_arm(images[0], static=True)
            self.assertEqual(harness.initramfs(images[0]), harness.initramfs(images[1]))


class LivePreflightTest(DeskTestCase):
    def test_live_runner_refuses_with_a_display(self):
        live = load("fc_desk_live_under_test", DESK / "fc_desk_live.py")
        os.environ["DISPLAY"] = ":0"
        try:
            with self.assertRaisesRegex(live.LiveRefusal, "DISPLAY"):
                live.preflight()
        finally:
            del os.environ["DISPLAY"]

    def test_live_runner_binds_the_r7_engine_and_kernel_pins(self):
        live = load("fc_desk_live_under_test", DESK / "fc_desk_live.py")
        pins = live.cell_image()
        self.assertEqual(pins["runtime_sha256"], "6f9e08df0a0072e3e7086c51ff434c034d705845e349175a01beb3f9cc025ce3")
        self.assertEqual(pins["kernel_sha256"], "398889caadb3cb768911db845638edb7e46223ad36f76f8e05790a520588577d")
        with tempfile.TemporaryDirectory() as root:
            fake = Path(root) / "firecracker"
            fake.write_bytes(b"not the pinned engine")
            with self.assertRaisesRegex(live.LiveRefusal, "pin differs"):
                live.pinned(fake, pins["runtime_sha256"])


if __name__ == "__main__":
    sys.dont_write_bytecode = True
    unittest.main()
