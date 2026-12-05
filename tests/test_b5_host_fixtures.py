#!/usr/bin/env python3
"""Regression controls for enrolled-host preconditions."""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))

from b5_host_fixtures import require_docker_endpoint, require_notepad_enrollment, require_user_invocation


def _stub(result):
    return {"active_invocation": lambda *args, **kwargs: result}


class RequireUserInvocationTests(unittest.TestCase):
    def test_none_skips(self) -> None:
        with patch("b5_host_fixtures.runpy.run_path", return_value=_stub(None)):
            with self.assertRaises(unittest.SkipTest):
                require_user_invocation(self)

    def test_non_hex_fails(self) -> None:
        with patch("b5_host_fixtures.runpy.run_path", return_value=_stub(("z" * 32, 1))):
            try:
                require_user_invocation(self)
            except AssertionError:
                return
            except unittest.SkipTest:
                self.fail("non-hex invocation must FAIL, not skip")
            self.fail("non-hex invocation must FAIL")

    def test_zero_id_fails(self) -> None:
        with patch("b5_host_fixtures.runpy.run_path", return_value=_stub(("0" * 32, 1))):
            try:
                require_user_invocation(self)
            except AssertionError:
                return
            except unittest.SkipTest:
                self.fail("zero invocation must FAIL, not skip")
            self.fail("zero invocation must FAIL")

    def test_non_int_entered_fails(self) -> None:
        with patch("b5_host_fixtures.runpy.run_path", return_value=_stub(("a" * 32, "x"))):
            try:
                require_user_invocation(self)
            except AssertionError:
                return
            except unittest.SkipTest:
                self.fail("non-int entered must FAIL, not skip")
            self.fail("non-int entered must FAIL")

    def test_valid_returns_without_skip(self) -> None:
        valid = ("a" * 32, 123456789)
        with patch("b5_host_fixtures.runpy.run_path", return_value=_stub(valid)):
            try:
                result = require_user_invocation(self)
            except unittest.SkipTest:
                self.fail("valid invocation must not skip")
            self.assertEqual(result, valid)

    def test_preflight_load_error_propagates(self) -> None:
        with patch("b5_host_fixtures.runpy.run_path", side_effect=SyntaxError("invalid preflight")):
            with self.assertRaisesRegex(SyntaxError, "invalid preflight"):
                require_user_invocation(self)


class RequireNotepadEnrollmentTests(unittest.TestCase):
    def test_present_absent_and_unusable_guardian(self) -> None:
        with tempfile.TemporaryDirectory() as scratch, patch.dict("os.environ", {}, clear=True):
            root = Path(scratch)
            profile = root / "profile.json"
            guardian = root / "guardian.json"
            setup = root / "setup.json"
            launcher = SimpleNamespace(DEFAULT_PROFILE_PATH=profile, DEFAULT_GUARDIAN_PATH=guardian)
            for path in (profile, guardian, setup):
                path.touch()
            require_notepad_enrollment(self, launcher, setup)
            guardian.unlink()
            with self.assertRaisesRegex(unittest.SkipTest, "notepad-vm guardian"):
                require_notepad_enrollment(self, launcher, setup)
            with patch.dict("os.environ", {"VP_B5_GUARDIAN": str(guardian)}):
                with self.assertRaisesRegex(AssertionError, "Explicit B5 enrollment"):
                    require_notepad_enrollment(self, launcher, setup)
            guardian.symlink_to(profile)
            with self.assertRaisesRegex(AssertionError, "notepad-vm guardian is unusable"):
                require_notepad_enrollment(self, launcher, setup)


class RequireDockerEndpointTests(unittest.TestCase):
    def test_only_a_missing_socket_path_skips(self) -> None:
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch)
            parent = root / "endpoint"
            parent.mkdir()
            with patch.dict("os.environ", {"DOCKER_HOST": f"unix://{parent / 'docker.sock'}"}, clear=True):
                with self.assertRaisesRegex(unittest.SkipTest, "enrolled B5 image"):
                    require_docker_endpoint(self)
                parent.rmdir()
                parent.touch()
                with self.assertRaises(NotADirectoryError):
                    require_docker_endpoint(self)


if __name__ == "__main__":
    unittest.main(verbosity=2)
