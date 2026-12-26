"""Hard limits for the disposable readers. Standard library only: it runs before anything else."""

import os
import shutil
from pathlib import Path

MEMORY = 384 * 1024 * 1024
_job = None  # Windows applies the limits while this handle is open.


def limit_process(cpu_seconds: int, processes: int = 1):
    if os.name == "posix":
        import resource

        resource.setrlimit(resource.RLIMIT_AS, (MEMORY,) * 2)
        resource.setrlimit(resource.RLIMIT_CPU, (cpu_seconds,) * 2)
        resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0))
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        resource.setrlimit(resource.RLIMIT_NOFILE, (32, 32))
    elif os.name == "nt":
        _limit_windows(cpu_seconds, processes)
    else:
        raise OSError("Unsupported system")


def _limit_windows(cpu_seconds, processes):
    """A Job Object: memory, CPU and process count. Closing it also ends the OCR program."""
    import ctypes
    from ctypes import wintypes

    class Basic(ctypes.Structure):
        _fields_ = [
            ("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
            ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
            ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
            ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD), ("SchedulingClass", wintypes.DWORD),
        ]

    class Extended(ctypes.Structure):
        _fields_ = [
            ("Basic", Basic), ("Io", ctypes.c_uint64 * 6), ("ProcessMemoryLimit", ctypes.c_size_t),
            ("JobMemoryLimit", ctypes.c_size_t), ("PeakProcessMemoryUsed", ctypes.c_size_t),
            ("PeakJobMemoryUsed", ctypes.c_size_t),
        ]

    global _job
    kernel = getattr(ctypes, "WinDLL")("kernel32", use_last_error=True)
    kernel.CreateJobObjectW.restype = wintypes.HANDLE
    kernel.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    kernel.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    info = Extended()
    # Process time, process count, process memory and "end everything when the job closes".
    info.Basic.LimitFlags = 0x2 | 0x8 | 0x100 | 0x2000
    info.Basic.PerProcessUserTimeLimit = cpu_seconds * 10_000_000
    info.Basic.ActiveProcessLimit = processes
    info.ProcessMemoryLimit = MEMORY
    job = kernel.CreateJobObjectW(None, None)
    if (not job or not kernel.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info))
            or not kernel.AssignProcessToJobObject(job, kernel.GetCurrentProcess())):
        raise OSError("Process limits unavailable")
    _job = job


def child_env() -> dict[str, str]:
    """The minimum a reader needs. Never the API settings or keys."""
    if os.name != "nt":
        return {"LANG": "C.UTF-8", "PATH": os.defpath}
    env = {key: value for key, value in os.environ.items() if key.upper() in {"SYSTEMROOT", "WINDIR", "TEMP", "TMP"}}
    root = os.environ.get("SYSTEMROOT", r"C:\Windows")
    return {**env, "PATH": str(Path(root) / "System32")}


def find_tesseract(configured: str = "") -> str:
    """Full path of the OCR program, or empty when it is not installed."""
    if configured:
        return configured if Path(configured).is_file() else ""
    if os.name != "nt":
        return "/usr/bin/tesseract" if Path("/usr/bin/tesseract").is_file() else ""
    folders = [os.environ.get("PROGRAMFILES"), os.environ.get("PROGRAMFILES(X86)")]
    if os.environ.get("LOCALAPPDATA"):
        folders.append(str(Path(os.environ["LOCALAPPDATA"]) / "Programs"))
    for folder in filter(None, folders):
        program = Path(folder) / "Tesseract-OCR" / "tesseract.exe"
        if program.is_file():
            return str(program)
    return shutil.which("tesseract") or ""
