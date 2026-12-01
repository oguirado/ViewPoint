# SPDX-License-Identifier: AGPL-3.0-only
"""Exercise actor ownership through independent fixture replay processes."""

import errno
import json
import os
import selectors
import signal
import subprocess
import sys
import unittest
from contextlib import contextmanager
from unittest.mock import patch

from ..kernel import KernelError, canonical_s
from ..playbox.test_playbox import canonical, digest, fence, packets, vector
from . import LiveCaptureRefused, capture_live, replay, replay_fixture, verify_retained_receipt
from . import test_actuation
from .test_actuation import RECEIPT_RUNGS, fixture, with_frames
from .test_retained_receipt import published

TIMEOUT = 10


def _inputs(kind, variant):
    rung = RECEIPT_RUNGS[kind]
    if variant == "nonce":
        return fixture(kind, rung, run_nonce="second-actor-run")
    if variant in ("epoch", "overflow"):
        def alternate_vector(target):
            playbox, records = vector(target)
            if variant == "epoch":
                playbox["actor"]["epoch"] += 1
                for row in (records[0], records[-1]):
                    row[1]["session"] = fence(playbox["actor"])
            else:
                playbox["limits"]["queue_messages"] = 1
            return playbox, records

        with patch.object(test_actuation, "vector", alternate_vector):
            return fixture(kind, rung)

    args = fixture(kind, rung)
    if variant in ("stale_restore", "missing_frame"):
        case, playbox, _, recordings = args
        _, source = vector(kind)
        records = with_frames(playbox, source, 0)
        if variant == "stale_restore":
            records[0][1]["state_digest_observed"] = digest(b"stale")
        else:
            del records[-2]
        witness = case["samples"][0]
        guest = b"".join(packets(playbox, records))
        recordings[witness["id"]] = guest, recordings[witness["id"]][1]
        witness["guest_sha256"] = digest(guest)
    return args


def _run_fixture(entry, kind, variant):
    args = _inputs(kind, variant)
    try:
        if entry == "verify":
            receipt = verify_retained_receipt(*published(kind), *args)
        else:
            receipt = replay_fixture(*args)
    except KernelError as error:
        return {"code": error.code, "rc": error.rc, "path": error.path}
    if variant == "retained" and canonical_s(receipt) != published(kind)[0]:
        raise AssertionError("retained receipt bytes changed")
    return {"status": receipt["status"], "sha256": digest(canonical_s(receipt))}


def _worker(mode, entry, kind, variant):
    original = replay.replay_playbox
    holding = False

    def guest(playbox, recording):
        nonlocal holding
        if mode == "challenge":
            raise AssertionError("second actor entered guest replay")
        if not holding:
            holding = True
            print(json.dumps({"held": playbox["actor"]["playbox_id"]}), flush=True)
            if sys.stdin.readline() != "release\n":
                raise AssertionError("actor did not receive release")
        return original(playbox, recording)

    if mode == "reopen":
        result = _run_fixture(entry, kind, variant)
    else:
        with patch.object(replay, "replay_playbox", guest):
            result = _run_fixture(entry, kind, variant)
    print(json.dumps(result), flush=True)
    if mode == "hold" and sys.stdin.readline() != "exit\n":
        raise AssertionError("actor process did not receive exit")


class CrossProcessActorTests(unittest.TestCase):
    def command(self, mode, entry, kind, variant):
        return [sys.executable, "-B", "-S", "-m", __name__, mode, entry, kind, variant]

    def receive(self, process):
        with selectors.DefaultSelector() as selector:
            selector.register(process.stdout, selectors.EVENT_READ)
            self.assertTrue(selector.select(TIMEOUT), "fixture subprocess timed out")
        line = process.stdout.readline()
        self.assertTrue(line, "fixture subprocess closed stdout")
        return json.loads(line)

    def send(self, process, token):
        process.stdin.write(token + "\n")
        process.stdin.flush()

    @contextmanager
    def holder(self, kind="web_app", variant="retained", entry="replay"):
        with subprocess.Popen(
            self.command("hold", entry, kind, variant),
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
        ) as process:
            try:
                actor = fixture(kind, RECEIPT_RUNGS[kind])[1]["actor"]
                self.assertEqual(self.receive(process), {"held": actor["playbox_id"]})
                yield process
            finally:
                if process.poll() is None:
                    process.kill()
                process.wait(timeout=TIMEOUT)

    def call(self, mode, entry, kind, variant="retained"):
        result = subprocess.run(
            self.command(mode, entry, kind, variant), capture_output=True, text=True, timeout=TIMEOUT,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def blocked(self, entry="replay", kind="web_app", variant="retained"):
        self.assertEqual(self.call("challenge", entry, kind, variant),
                         {"code": "second_actor", "rc": 5, "path": "$/actor"})

    def retained(self, kind):
        return {"status": "OK", "sha256": published(kind)[1]}

    def test_one_playbox_across_processes_and_entry_points(self):
        for variant in ("epoch", "nonce"):
            with self.subTest(variant=variant):
                self.assertEqual(self.call("reopen", "replay", "web_app", variant)["status"], "OK")
        with self.holder(entry="verify") as process:
            self.blocked("verify")
            for variant in ("retained", "epoch", "nonce"):
                with self.subTest(variant=variant):
                    self.blocked(variant=variant)
            for kind in ("desktop_program", "small_game"):
                with self.subTest(kind=kind):
                    self.assertEqual(self.call("reopen", "verify", kind), self.retained(kind))
            self.send(process, "release")
            self.assertEqual(self.receive(process), self.retained("web_app"))
            self.assertEqual(self.call("reopen", "verify", "web_app"), self.retained("web_app"))
            self.send(process, "exit")
            self.assertEqual(process.wait(timeout=TIMEOUT), 0)

    def test_validation_failure_releases_while_holder_process_stays_alive(self):
        for kind, variant, code, rc in (
            ("web_app", "stale_restore", "restore_state_mismatch", 4),
            ("desktop_program", "missing_frame", "missing_frame", 2),
            ("web_app", "overflow", "queue_overflow", 6),
        ):
            with self.subTest(variant=variant), self.holder(kind, variant) as process:
                self.blocked(kind=kind)
                self.send(process, "release")
                failure = self.receive(process)
                self.assertEqual((failure["code"], failure["rc"]), (code, rc))
                self.assertEqual(self.call("reopen", "verify", kind), self.retained(kind))
                self.send(process, "exit")
                self.assertEqual(process.wait(timeout=TIMEOUT), 0)

    def test_abrupt_exit_releases_playbox(self):
        with self.holder() as process:
            self.blocked("verify")
            process.kill()
            self.assertEqual(process.wait(timeout=TIMEOUT), -signal.SIGKILL)
            self.assertEqual(self.call("reopen", "verify", "web_app"), self.retained("web_app"))

    def test_forked_reader_cannot_keep_a_finished_replay_locked(self):
        read_end, write_end = os.pipe()
        reader = None
        original = replay.replay_playbox

        def guest(playbox, recording):
            nonlocal reader
            if reader is None:
                reader = os.fork()
                if reader == 0:
                    os.close(write_end)
                    os.read(read_end, 1)
                    os._exit(0)
                self.blocked()
            return original(playbox, recording)

        try:
            with patch.object(replay, "replay_playbox", guest):
                self.assertEqual(_run_fixture("replay", "web_app", "retained"), self.retained("web_app"))
            self.assertEqual(self.call("reopen", "verify", "web_app"), self.retained("web_app"))
        finally:
            os.close(write_end)
            os.close(read_end)
            if reader:
                os.waitpid(reader, 0)

    def test_lock_failure_fails_closed_and_live_refuses_before_acquisition(self):
        with patch("socket.socket", side_effect=OSError(errno.EMFILE, "fixture socket unavailable")) as acquire:
            with self.assertRaises(LiveCaptureRefused) as raised:
                capture_live()
            self.assertEqual((raised.exception.status, raised.exception.rc), ("INCOMPLETE", 3))
            self.assertEqual(raised.exception.firecracker_n1_product, "HOLD")
            acquire.assert_not_called()
            with patch.object(replay, "replay_playbox", side_effect=AssertionError("guest replay entered")):
                failure = _run_fixture("replay", "web_app", "retained")
            self.assertEqual(failure, {"code": "actor_lock_unavailable", "rc": 3, "path": "$/actor"})


if __name__ == "__main__":
    _worker(*sys.argv[1:])
