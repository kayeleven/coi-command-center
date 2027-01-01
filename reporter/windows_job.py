"""Private, non-inheritable Windows job for an inference launcher and its descendants."""
from contextlib import contextmanager
import ctypes as c
from ctypes.wintypes import BOOL, DWORD, HANDLE

kernel = c.WinDLL("kernel32", use_last_error=True)
KILL_ON_JOB_CLOSE = 0x2000
EXTENDED_LIMIT_INFORMATION = 9
PROCESS_SET_QUOTA = 0x0100
PROCESS_TERMINATE = 0x0001


class BasicLimits(c.Structure):
    _fields_ = [
        ("process_time", c.c_int64), ("job_time", c.c_int64), ("flags", DWORD),
        ("min_working_set", c.c_size_t), ("max_working_set", c.c_size_t),
        ("active_process_limit", DWORD), ("affinity", c.c_size_t),
        ("priority", DWORD), ("scheduling", DWORD),
    ]


class ExtendedLimits(c.Structure):
    _fields_ = [("basic", BasicLimits), ("io_counters", c.c_uint64 * 6),
                ("memory_limits_and_peaks", c.c_size_t * 4)]


def checked(result, func, args):
    if not result:
        raise c.WinError(c.get_last_error())
    return result


def api(name, result, *args):
    fn = getattr(kernel, name)
    fn.argtypes = args
    fn.restype = result
    fn.errcheck = checked
    return fn


create_job = api("CreateJobObjectW", HANDLE, c.c_void_p, c.c_wchar_p)
set_limits = api("SetInformationJobObject", BOOL, HANDLE, DWORD, c.c_void_p, DWORD)
open_process = api("OpenProcess", HANDLE, DWORD, BOOL, DWORD)
assign = api("AssignProcessToJobObject", BOOL, HANDLE, HANDLE)
close = api("CloseHandle", BOOL, HANDLE)


@contextmanager
def kill_on_close(pid):
    job = create_job(None, None)
    try:
        limits = ExtendedLimits()
        limits.basic.flags = KILL_ON_JOB_CLOSE
        set_limits(job, EXTENDED_LIMIT_INFORMATION, c.byref(limits), c.sizeof(limits))
        process = open_process(PROCESS_SET_QUOTA | PROCESS_TERMINATE, False, pid)
        try:
            assign(job, process)
        finally:
            close(process)
        yield
    finally:
        close(job)
