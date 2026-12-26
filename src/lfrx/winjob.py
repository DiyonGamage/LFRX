"""Group Windows child processes so a timeout can stop descendants, too."""

import ctypes
from ctypes import wintypes


class Job:
    """Windows-only. Hosts that disallow nested jobs fall back to taskkill."""

    def __init__(self, proc):
        dll = ctypes.WinDLL("kernel32", use_last_error=True)
        dll.CreateJobObjectW.argtypes = (ctypes.c_void_p, wintypes.LPCWSTR)
        dll.CreateJobObjectW.restype = wintypes.HANDLE
        dll.AssignProcessToJobObject.argtypes = (wintypes.HANDLE, wintypes.HANDLE)
        dll.TerminateJobObject.argtypes = (wintypes.HANDLE, wintypes.UINT)
        dll.CloseHandle.argtypes = (wintypes.HANDLE,)
        self.dll = dll
        self.handle = dll.CreateJobObjectW(None, None)
        # CPython retains the process handle for the lifetime of Popen.
        if self.handle and not dll.AssignProcessToJobObject(self.handle, int(proc._handle)):
            dll.CloseHandle(self.handle)
            self.handle = None

    def stop(self):
        return bool(self.handle and self.dll.TerminateJobObject(self.handle, 1))

    def close(self):
        if self.handle:
            self.stop()
            self.dll.CloseHandle(self.handle)
            self.handle = None
