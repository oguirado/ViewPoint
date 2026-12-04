"""Startup-failure settlement contract of the B5 desk driver.

An uncertain or retryable startup outcome stays with the original run and is
reconciled through its own command; only a proven failure is retired inside
``--open``. Staged live inventory is registered only from an explicit binding to
the signed launch intent. The host boot id is read through a bounded helper.
"""

from __future__ import annotations

from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
for _entry in (ROOT / "daemon-adapter/internal/headless", ROOT / "daemon-adapter/tools"):
    if str(_entry) not in sys.path:
        sys.path.insert(0, str(_entry))

import b5_desk_driver as driver
from fc_boot import digest, write_record
from fc_boot_owner import read_record
from qemu_desk import DeskRefusal


RUN_ID = "4" * 32
ATTEMPT_ID = "5" * 32
STOP = ["driver", "--run-id", RUN_ID, "--stop"]
OPEN = ["driver", "--run-id", RUN_ID, "--open"]


class _Journal:
    """Custody journal reader double: only the persisted record shape matters here."""

    def __init__(self, record=None):
        self.journal, self.cleanup = object(), object()
        self.records = {id(self.journal): record, id(self.cleanup): None}

    def _load(self, path):
        return self.records[id(path)]


class StartupFailureClassificationTests(unittest.TestCase):
    def test_uncertain_and_retryable_refusals_are_not_proven_failures(self):
        uncertain = [
            DeskRefusal("OUTCOME_UNKNOWN", "a" * 32, ["driver", "--replay"]),
            DeskRefusal("SERVER_BUSY", "a" * 32, STOP),
            driver.DriverRefusal("DESK_LAUNCH_FAILED", "retry later", STOP, 5),
            driver.DriverRefusal("TOOLS_NEXT_NOT_READY", "retry open", OPEN),
            driver.DriverRefusal("OUTCOME_UNKNOWN", "unknown", STOP),
            KeyboardInterrupt(),
        ]
        for error in uncertain:
            with self.subTest(error=type(error).__name__, reply=getattr(error, "reply", None)):
                self.assertFalse(driver._startup_failure_proven(error, STOP))

    def test_driver_proven_failures_name_the_same_run_stop(self):
        for error in (driver.DriverRefusal("DESK_LAUNCH_UNHEALTHY", "unhealthy", STOP),
                      driver.DriverRefusal("DESK_NEVER_STARTED", "no birth", STOP),
                      OSError("local activation failure")):
            with self.subTest(error=repr(error)):
                self.assertTrue(driver._startup_failure_proven(error, STOP))

    def test_an_open_tools_transaction_is_reported_as_pending(self):
        pending = {"socket": "s", "request": {"op": "register_desk_launch", "body": {},
                                             "transaction_id": "b" * 32}, "args": [], "settled": False}
        self.assertEqual(driver._pending_custody_transaction(_Journal(pending)), "b" * 32)
        self.assertIsNone(driver._pending_custody_transaction(_Journal({**pending, "settled": True})))
        self.assertIsNone(driver._pending_custody_transaction(_Journal(None)))


class _Custody:
    """Tools client double whose register call predates the optional keywords."""

    def __init__(self):
        self.calls = []

    def verify_launch_intent(self, *args, **kwargs):
        return None

    def register_desk_launch(self, grant, launch_token, reference, transaction_id):
        self.calls.append((grant["attempt_id"], launch_token, reference, transaction_id))
        return {"schema": "vp.desk_launch_receipt/v1", "launch_token": launch_token}


class StagedInventoryRegistrationTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="b5-staged-")
        self.addCleanup(temporary.cleanup)
        self.attempt = Path(temporary.name).resolve()
        self.grant = {"attempt_id": ATTEMPT_ID}
        self.claim = {"attempt_id": ATTEMPT_ID, "create_request_sha256": "c" * 64}
        self.intent = {"launch_token": "d" * 32, "transaction_id": "e" * 32}
        self.inventory = {"claim": self.claim, "scope": {"path": str(self.attempt / "scope")}}
        self.reference = {"id": f"desk-launch-{ATTEMPT_ID}", "sha256": digest(self.inventory)}
        # Inventory, profile and guardian verification have their own controls;
        # these cases isolate the intent binding and the Tools client call.
        self.enterContext(patch.object(driver, "checked_launch", side_effect=lambda inv, *a: inv))
        self.enterContext(patch.object(driver, "load_profile", return_value=({}, "f" * 64)))
        self.enterContext(patch.object(driver, "load_guardian_policy", return_value=({}, {})))
        self.enterContext(patch.object(driver, "check_guardian", return_value=None))

    def staged(self, **override):
        record = {"inventory": self.inventory, "evidence_ref": self.reference,
                  "launch_token": self.intent["launch_token"],
                  "intent_transaction_id": self.intent["transaction_id"],
                  "intent_receipt_sha256": digest(self.intent), **override}
        for key in [key for key, value in record.items() if value is None]:
            del record[key]
        write_record(self.attempt / "launch.json", record, replace=True)

    def register(self, custody):
        return driver.register_inventory_for_stop(self.attempt, custody, {"cgroup_root": "/", "profile": {}},
                                                  self.grant, self.claim, self.intent, RUN_ID, STOP)

    def test_staged_inventory_must_name_its_intent_binding(self):
        for missing in ("intent_transaction_id", "intent_receipt_sha256"):
            with self.subTest(missing=missing):
                self.staged(**{missing: None})
                custody = _Custody()
                with self.assertRaises(driver.DriverRefusal) as refused:
                    self.register(custody)
                self.assertEqual(refused.exception.reply["code"], "DESK_CUSTODY_UNPROVED")
                self.assertEqual(refused.exception.reply["next_command"]["argv"], STOP)
                self.assertEqual(custody.calls, [])
                self.assertNotIn("launch_receipt", read_record(self.attempt / "launch.json"))

    def test_registration_supports_a_custody_client_without_optional_keywords(self):
        self.staged()
        custody = _Custody()
        self.register(custody)
        self.assertEqual(custody.calls, [(ATTEMPT_ID, self.intent["launch_token"], self.reference,
                                          driver.launch_transactions(RUN_ID)["register_desk_launch"])])
        self.assertEqual(read_record(self.attempt / "launch.json")["launch_receipt"]["launch_token"],
                         self.intent["launch_token"])


class BoundedBootIdTests(unittest.TestCase):
    def read(self, content):
        with tempfile.TemporaryDirectory(prefix="b5-boot-") as directory:
            path = Path(directory) / "boot_id"
            path.write_bytes(content)
            with patch.object(driver, "BOOT_ID", path):
                return driver.read_boot_id()

    def test_reads_the_host_boot_id(self):
        self.assertRegex(driver.read_boot_id(), r"\A[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}\Z")
        value = "0123abcd-0000-4000-8000-00000000beef"
        self.assertEqual(self.read(value.encode() + b"\n"), value)

    def test_rejects_oversized_or_malformed_boot_ids(self):
        for content in (b"0123abcd-0000-4000-8000-00000000beef" + b"0" * (1 << 20), b"", b"not-a-boot-id\n",
                        b"0123ABCD-0000-4000-8000-00000000BEEF\n"):
            with self.subTest(size=len(content)):
                with self.assertRaises(ValueError):
                    self.read(content)


if __name__ == "__main__":
    unittest.main()
