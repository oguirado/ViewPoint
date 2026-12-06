# SPDX-License-Identifier: AGPL-3.0-only
"""Isolated production scope, CUDA readback, replay and encoding controls."""
import contextlib
import io
import os
from pathlib import Path
from subprocess import CompletedProcess
import tempfile
import unittest
from unittest.mock import patch

from viewpoint.episode_local import common as C, gpu, host, media, reopen


class ProductionGPU(unittest.TestCase):
    def assert_hold(self, reason, operation, *args):
        with self.assertRaises(C.Refusal) as failure:
            operation(*args)
        self.assertEqual(failure.exception.reason, reason)

    def test_scopes_and_environment(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(host.cap_bytes(), 8 * host.GIB)
            self.assertEqual(host.cap_bytes("prod-gpu"), 16 * host.GIB)
        with patch.dict(os.environ, {"VP_EPISODE_MEMORY_MAX": "16G"}, clear=True):
            self.assert_hold("HOLD_SCOPE", host.cap_bytes, "gate-det")
        limits = {"memory.high": str(14 * host.GIB), "memory.max": str(16 * host.GIB), "memory.swap.max": "0"}
        self.assertTrue(host.matches_scope(16 * host.GIB, 15, ("test.scope", limits, list(range(16)), 15)))
        self.assertFalse(host.matches_scope(8 * host.GIB, 15, ("test.scope", limits, list(range(16)), 15)))
        environment = host.profile_environment(host.RUNTIME, "prod-gpu")
        self.assertTrue(environment["__EGL_VENDOR_LIBRARY_FILENAMES"].endswith("10_nvidia.json"))
        for key in ("LIBGL_ALWAYS_SOFTWARE", "GALLIUM_DRIVER", "OMP_NUM_THREADS"):
            self.assertNotIn(key, environment)
        self.assertEqual(host.profile_environment(host.RUNTIME, "gate-det"), host.RUNTIME)

    def test_configuration_mismatch_is_logged(self):
        with tempfile.TemporaryDirectory() as work, contextlib.redirect_stderr(io.StringIO()) as log:
            path = Path(work) / "config.h"
            path.write_text("changed")
            evidence = {}
            with patch.object(host, "CUDA_CONFIG", path):
                self.assertIsNone(host.gb10_kernel_config(Path(work), evidence))
            self.assertIn("config SHA-256 mismatch", log.getvalue())
            self.assertEqual(evidence["observed_sha256"], C.sha_file(path))
            host.check_kernel_config(evidence)
            self.assert_hold("HOLD_CONFIG", host.check_kernel_config, evidence | {"reason": ""})

    def test_retry_is_bounded_and_specific(self):
        reasons = []
        with patch.object(gpu.time, "sleep"), patch("builtins.print"):
            operation = unittest.mock.Mock(side_effect=[RuntimeError("cuDevicePrimaryCtxRetain status 2"), 17])
            self.assertEqual(gpu.retry_allocation(operation, reasons, "test"), 17)
            self.assertEqual(operation.call_count, 2)
            self.assertEqual(len(reasons), 1)
            for message, count in (("cuda unrelated", 1), ("out of memory", 2)):
                operation = unittest.mock.Mock(side_effect=RuntimeError(message))
                with self.assertRaises(RuntimeError):
                    gpu.retry_allocation(operation, [], "test")
                self.assertEqual(operation.call_count, count)

    def test_guided_device_and_reopen_policy(self):
        row = {"device": {"backend": "CUDA", "name": "GB10", "nodes": ["/dev/nvidia0", "/dev/nvidiactl"]},
               "oidn": {"backend": "CUDA", "name": "GB10", "version": 20501}}
        gpu.require_guided_cuda(row)
        self.assert_hold("HOLD_DEVICE", gpu.require_guided_cuda, row | {"oidn": row["oidn"] | {"backend": "CPU"}})
        witness = {"method": "decoded-pixel-ssim-mae", "envelope": reopen.ENVELOPE, "limits": reopen.LIMITS,
                   "ssim": 0.99, "rgb8_mae": 1.0}
        reopen.gate(witness)
        self.assert_hold("HOLD_REOPEN", reopen.gate, witness | {"method": "exact-sha256"})
        self.assert_hold("HOLD_REOPEN", reopen.gate, witness | {"rgb8_mae": 4.0})

    def test_nvenc_requires_a_successful_probe(self):
        encoders = CompletedProcess([], 0, b" V....D h264_nvenc NVIDIA NVENC H.264\n")
        for code, expected in ((0, "h264_nvenc"), (1, "libx264")):
            with patch.object(media, "capture", side_effect=[encoders, CompletedProcess([], code, b"", b"probe error")]):
                args, evidence = media.video_encoder("prod-gpu", "fast", 12)
            self.assertEqual(args[0], expected)
            self.assertEqual(evidence["probe_rc"], code)
        with patch.object(media, "capture") as capture:
            self.assertEqual(media.video_encoder("gate-det", "fast", 12)[0][0], "libx264")
            capture.assert_not_called()
        for listing in (CompletedProcess([], 0, b""), CompletedProcess([], 1, b"")):
            with patch.object(media, "capture", return_value=listing) as capture:
                options, evidence = media.video_encoder("prod-gpu", "fast", 12)
            self.assertEqual(options, ["libx264", "-preset", "fast", "-crf", "12"])
            self.assertFalse(evidence["listed"])
            self.assertTrue(evidence["fallback_reason"])
            capture.assert_called_once()


if __name__ == "__main__":
    unittest.main()
