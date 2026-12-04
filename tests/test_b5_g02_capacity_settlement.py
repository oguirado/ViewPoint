"""Discoverable entry for the capacity-refusal settlement acceptance case.

The case needs the pinned Tools fixture the driver integration module builds, so
it lives beside that fixture. This module carries it into ``tests/`` discovery:
the same assertion runs here. The pinned archive (``VP_TOOLS_ARCHIVE_FILE`` or
``VP_TOOLS_REPO``) is required: without it every case fails and names the
variables, so a runner that forgets the fixture never reads a vacuous green.
"""

import os
from pathlib import Path
import subprocess
import sys
import unittest


REPO = Path(__file__).resolve().parents[1]
HEADLESS = REPO / "daemon-adapter/internal/headless"

CASE = ("b5_desk_driver_integration.DriverDeskLifecycle"
        ".test_capacity_refusal_stop_closes_the_original_run_without_reserving")
STARTUP_CASE = ("b5_desk_driver_integration.DriverDeskLifecycle"
                ".test_registered_startup_failure_retires_the_original_grant_once")
UNREGISTERED_CASE = ("b5_desk_driver_integration.DriverDeskLifecycle"
                     ".test_unregistered_live_startup_failure_retires_the_original_grant_once")
UNKNOWN_CASE = ("b5_desk_driver_integration.DriverDeskLifecycle"
                ".test_unknown_registration_outcome_reconciles_the_original_run_without_stopping")
SETTLEMENT_REPLAY_CASE = ("b5_desk_driver_integration.DriverDeskLifecycle"
                          ".test_failed_startup_settlement_emits_a_stop_that_settles_the_original_run")
GUARDIAN_CASE = ("b5_desk_driver_integration.DriverDeskLifecycle"
                 ".test_driver_refuses_a_loose_guardian_and_settles_the_original_run_once")
UNRESTORABLE_GUARDIAN_CASE = ("b5_desk_driver_integration.DriverDeskLifecycle"
                              ".test_unrestorable_guardian_keeps_the_desk_until_the_emitted_stop_settles_it")
KILLED_AFTER_BIRTH_CASE = ("b5_desk_driver_integration.DriverDeskLifecycle"
                           ".test_kill_between_birth_and_launch_registration_settles_the_original_run")
STOP_TERMINAL_CASE = ("b5_desk_driver_integration.DriverDeskLifecycle"
                      ".test_saved_stop_terminal_replays_only_with_its_signed_release")
PSI_CASE = ("b5_desk_driver_integration.DriverDeskLifecycle"
            ".test_psi_refusal_closes_its_own_run_before_the_authority_stops")
ADOPT_CASE = ("b5_desk_driver_integration.DriverDeskLifecycle"
              ".test_a_restarted_authority_settles_a_stopped_never_born_run_once")
RE_RECOVER_CASE = ("b5_desk_driver_integration.DriverDeskLifecycle"
                   ".test_re_recovering_a_settled_never_born_run_changes_nothing")
REQUIRED_FIXTURE_ENV = ("VP_TOOLS_ARCHIVE_FILE", "VP_TOOLS_REPO")


class CapacitySettlementTests(unittest.TestCase):
    def setUp(self):
        if not any(os.environ.get(name) for name in REQUIRED_FIXTURE_ENV):
            self.fail("The settlement gate needs the pinned Tools fixture: set VP_TOOLS_ARCHIVE_FILE to the "
                      "pinned Tools archive (or VP_TOOLS_REPO to a checkout holding the pinned revision).")

    def run_case(self, name):
        # Keep the archive's top-level tools package inside the case process.
        code = """import sys, unittest
suite = unittest.defaultTestLoader.loadTestsFromName(sys.argv[1])
result = unittest.TextTestRunner().run(suite)
sys.exit(0 if result.testsRun == 1 and result.wasSuccessful() and not result.skipped else 1)
"""
        result = subprocess.run(
            [sys.executable, "-B", "-c", code, name], cwd=REPO,
            env=dict(os.environ, PYTHONPATH=str(HEADLESS)),
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=150,
        )
        self.assertEqual(result.returncode, 0, result.stdout[-4000:])

    def test_the_emitted_stop_closes_the_original_run_without_reserving(self):
        self.run_case(CASE)

    def test_startup_failure_and_emitted_stop_settle_the_original_grant(self):
        self.run_case(STARTUP_CASE)

    def test_unregistered_live_startup_failure_settles_the_original_grant(self):
        self.run_case(UNREGISTERED_CASE)

    def test_unknown_startup_outcome_is_reconciled_for_the_original_run(self):
        self.run_case(UNKNOWN_CASE)

    def test_emitted_stop_settles_after_failed_startup_settlement(self):
        self.run_case(SETTLEMENT_REPLAY_CASE)

    def test_guardian_mismatch_during_startup_settles_the_original_run_once(self):
        self.run_case(GUARDIAN_CASE)

    def test_unrestorable_guardian_keeps_the_desk_for_the_emitted_stop(self):
        self.run_case(UNRESTORABLE_GUARDIAN_CASE)

    def test_kill_between_birth_and_launch_registration_settles_the_original_run(self):
        self.run_case(KILLED_AFTER_BIRTH_CASE)

    def test_saved_stop_terminal_is_bound_to_its_signed_release(self):
        self.run_case(STOP_TERMINAL_CASE)

    def test_a_psi_refusal_leaves_no_open_run(self):
        self.run_case(PSI_CASE)

    def test_a_restarted_authority_adopts_and_settles_a_never_born_run(self):
        self.run_case(ADOPT_CASE)

    def test_re_recovering_a_settled_run_is_idempotent(self):
        self.run_case(RE_RECOVER_CASE)
