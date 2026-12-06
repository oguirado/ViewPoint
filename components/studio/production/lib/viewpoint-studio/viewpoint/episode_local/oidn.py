# SPDX-License-Identifier: AGPL-3.0-only
"""Bindings for the locally built Open Image Denoise CUDA filter."""
import ctypes as ct
from pathlib import Path

from . import common as C

CUDA = 3  # OIDNDeviceType
FLOAT3 = 3  # OIDNFormat


def install_root():
    return Path.home() / ".local/opt/oidn-build/install"


class Denoiser:
    def __init__(self, library):
        try:
            self.api = ct.CDLL(str(library))
        except OSError as exc:
            raise C.Refusal("HOLD_DEVICE", f"OIDN CUDA library: {exc}") from exc
        self.device = self.filter = None
        self.buffers = []
        self.shape = None
        p, i, s, b, z = ct.c_void_p, ct.c_int, ct.c_char_p, ct.c_bool, ct.c_size_t
        for name, result, args in (
            ("GetNumPhysicalDevices", i, ()),
            ("GetPhysicalDeviceInt", i, (i, s)),
            ("GetPhysicalDeviceString", s, (i, s)),
            ("NewDeviceByID", p, (i,)),
            ("CommitDevice", None, (p,)),
            ("GetDeviceInt", i, (p, s)),
            ("GetDeviceError", i, (p, ct.POINTER(s))),
            ("ReleaseDevice", None, (p,)),
            ("NewBuffer", p, (p, z)),
            ("WriteBuffer", None, (p, z, z, p)),
            ("ReadBuffer", None, (p, z, z, p)),
            ("ReleaseBuffer", None, (p,)),
            ("NewFilter", p, (p, s)),
            ("SetFilterImage", None, (p, s, p, i, z, z, z, z, z)),
            ("SetFilterBool", None, (p, s, b)),
            ("CommitFilter", None, (p,)),
            ("ExecuteFilter", None, (p,)),
            ("ReleaseFilter", None, (p,)),
        ):
            function = getattr(self.api, "oidn" + name)
            function.restype, function.argtypes = result, args
            setattr(self, name, function)
        devices = [index for index in range(self.GetNumPhysicalDevices())
                   if self.GetPhysicalDeviceInt(index, b"type") == CUDA]
        C.require(devices, "HOLD_DEVICE", "OIDN reported no CUDA physical device")
        self.index = devices[0]
        self.library = str(library)
        self.device = self.NewDeviceByID(self.index)
        try:
            self.check("initialize")
            C.require(self.device, "HOLD_DEVICE", "OIDN returned a null CUDA device")
            self.CommitDevice(self.device)
            self.check("commit CUDA device")
            self.readback()
        except BaseException:
            self.close()
            raise

    def check(self, operation):
        message = ct.c_char_p()
        status = self.GetDeviceError(self.device, ct.byref(message))
        if status:
            detail = (message.value or b"no error message").decode(errors="replace")
            raise C.Refusal("HOLD_DEVICE", f"OIDN {operation}: {detail} (status {status})")

    def readback(self):
        kind = self.GetDeviceInt(self.device, b"type")
        version = self.GetDeviceInt(self.device, b"version")
        name = self.GetPhysicalDeviceString(self.index, b"name")
        self.check("device readback")
        C.require(kind == CUDA and name and version > 0, "HOLD_DEVICE", "OIDN CUDA device readback failed")
        return {"backend": "CUDA", "name": name.decode(), "version": version, "library": self.library}

    def release_filter(self):
        if self.filter:
            self.ReleaseFilter(self.filter)
            self.filter = None
        for buffer in self.buffers:
            self.ReleaseBuffer(buffer)
        self.buffers.clear()
        self.shape = None

    def close(self):
        self.release_filter()
        if self.device:
            self.ReleaseDevice(self.device)
            self.device = None

    def execute(self, beauty, albedo, normal):
        import numpy as np

        height, width, _ = beauty.shape
        if self.shape != beauty.shape:
            self.release_filter()
            self.filter = self.NewFilter(self.device, b"RT")
            self.check("create RT filter")
            for name in (b"color", b"albedo", b"normal", b"output"):
                buffer = self.NewBuffer(self.device, beauty.nbytes)
                self.check("allocate image")
                self.buffers.append(buffer)
                self.SetFilterImage(self.filter, name, buffer, FLOAT3, width, height, 0, 0, 0)
            self.SetFilterBool(self.filter, b"hdr", True)
            self.CommitFilter(self.filter)
            self.check("commit RT filter")
            self.shape = beauty.shape
        for buffer, pixels in zip(self.buffers[:3], (beauty, albedo, normal), strict=True):
            self.WriteBuffer(buffer, 0, pixels.nbytes, pixels.ctypes.data)
        self.ExecuteFilter(self.filter)
        self.check("execute RT filter")
        filtered = np.empty_like(beauty)
        self.ReadBuffer(self.buffers[3], 0, filtered.nbytes, filtered.ctypes.data)
        self.check("read output")
        C.require(np.isfinite(filtered).all(), "HOLD_COLOR", "nonfinite OIDN output")
        return filtered, self.readback()
