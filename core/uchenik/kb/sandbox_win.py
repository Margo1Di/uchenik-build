"""Windows: проверка в AppContainer без сети и без чужих файлов.

Если контейнер не поднялся, проверка не запускается. Тихого запуска в обычном процессе нет.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


# CreateAppContainerProfile и DeriveAppContainerSidFromAppContainerName возвращают HRESULT.
# 0 — успех. -2147024713 и 0x800700B7 — один и тот же код: профиль уже есть.
ALREADY_EXISTS = 0x800700B7


def hresult_code(hr: int) -> int:
    code = int(hr)
    if code < 0:
        code &= 0xFFFFFFFF
    return code


def hresult_ok(hr: int) -> bool:
    return hresult_code(hr) == 0


def run_in_container(workspace: Path, python: str, timeout: int) -> dict:
    if sys.platform != "win32":
        return {"ok": False, "detail": "Это не Windows. Проверку не запускаю."}
    try:
        return _run(workspace, python, timeout)
    except OSError as exc:
        return {
            "ok": False,
            "detail": f"На Windows не удалось отделить проверку от сети и чужих файлов ({exc}). Проверку не запускаю.",
        }
    except subprocess.TimeoutExpired:
        return {"ok": False, "detail": "Проверка не уложилась во время и остановлена."}


def _run(workspace: Path, python: str, timeout: int) -> dict:
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    userenv = ctypes.WinDLL("userenv", use_last_error=True)
    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    userenv.CreateAppContainerProfile.argtypes = [
        wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.LPCWSTR,
        ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(ctypes.c_void_p),
    ]
    userenv.CreateAppContainerProfile.restype = ctypes.c_long
    userenv.DeriveAppContainerSidFromAppContainerName.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_void_p)]
    userenv.DeriveAppContainerSidFromAppContainerName.restype = ctypes.c_long
    advapi32.ConvertSidToStringSidW.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_wchar_p)]
    advapi32.ConvertSidToStringSidW.restype = wintypes.BOOL
    advapi32.FreeSid.argtypes = [ctypes.c_void_p]
    advapi32.FreeSid.restype = ctypes.c_void_p

    sid = ctypes.c_void_p()
    name = "UchenikPractice"
    try:
        hr = hresult_code(int(userenv.CreateAppContainerProfile(name, name, "Практика Ученика", None, 0, ctypes.byref(sid))))
    except OSError as exc:
        hr = hresult_code(int(getattr(exc, "winerror", 0) or 0))
    if hr == ALREADY_EXISTS:
        sid = ctypes.c_void_p()
        derived = hresult_code(int(userenv.DeriveAppContainerSidFromAppContainerName(name, ctypes.byref(sid))))
        if not hresult_ok(derived) or not sid.value:
            raise OSError(f"не удалось открыть уже существующий контейнер приложения ({derived})")
    elif not hresult_ok(hr):
        raise OSError(f"контейнер приложения не создан ({hr})")
    text = ctypes.c_wchar_p()
    if not advapi32.ConvertSidToStringSidW(sid, ctypes.byref(text)) or not text.value:
        raise OSError("не удалось назвать контейнер")
    sid_text = text.value
    icacls = str(Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "icacls.exe")
    for folder in {str(workspace), sys.base_prefix, str(Path(python).resolve().parent)}:
        done = subprocess.run(
            [icacls, folder, "/grant", f"*{sid_text}:(OI)(CI)M", "/T", "/C"],
            capture_output=True,
            check=False,
            timeout=60,
        )
        if done.returncode not in (0, 5):
            raise OSError("не удалось открыть контейнеру только рабочую папку")

    class SECURITY_CAPABILITIES(ctypes.Structure):
        _fields_ = [
            ("AppContainerSid", ctypes.c_void_p),
            ("Capabilities", ctypes.c_void_p),
            ("CapabilityCount", wintypes.DWORD),
            ("Reserved", wintypes.DWORD),
        ]

    class STARTUPINFOW(ctypes.Structure):
        _fields_ = [
            ("cb", wintypes.DWORD),
            ("lpReserved", wintypes.LPWSTR),
            ("lpDesktop", wintypes.LPWSTR),
            ("lpTitle", wintypes.LPWSTR),
            ("dwX", wintypes.DWORD),
            ("dwY", wintypes.DWORD),
            ("dwXSize", wintypes.DWORD),
            ("dwYSize", wintypes.DWORD),
            ("dwXCountChars", wintypes.DWORD),
            ("dwYCountChars", wintypes.DWORD),
            ("dwFillAttribute", wintypes.DWORD),
            ("dwFlags", wintypes.DWORD),
            ("wShowWindow", wintypes.WORD),
            ("cbReserved2", wintypes.WORD),
            ("lpReserved2", ctypes.POINTER(ctypes.c_byte)),
            ("hStdInput", wintypes.HANDLE),
            ("hStdOutput", wintypes.HANDLE),
            ("hStdError", wintypes.HANDLE),
        ]

    class STARTUPINFOEXW(ctypes.Structure):
        _fields_ = [("StartupInfo", STARTUPINFOW), ("lpAttributeList", ctypes.c_void_p)]

    class PROCESS_INFORMATION(ctypes.Structure):
        _fields_ = [
            ("hProcess", wintypes.HANDLE),
            ("hThread", wintypes.HANDLE),
            ("dwProcessId", wintypes.DWORD),
            ("dwThreadId", wintypes.DWORD),
        ]

    size = ctypes.c_size_t(0)
    kernel32.InitializeProcThreadAttributeList(None, 1, 0, ctypes.byref(size))
    attributes = ctypes.create_string_buffer(size.value)
    if not kernel32.InitializeProcThreadAttributeList(attributes, 1, 0, ctypes.byref(size)):
        raise OSError("не удалось подготовить запуск")
    caps = SECURITY_CAPABILITIES(sid, None, 0, 0)
    if not kernel32.UpdateProcThreadAttribute(
        attributes,
        0,
        0x20009,
        ctypes.byref(caps),
        ctypes.sizeof(caps),
        None,
        None,
    ):
        raise OSError("не удалось запретить контейнеру сеть")
    startup = STARTUPINFOEXW()
    startup.StartupInfo.cb = ctypes.sizeof(STARTUPINFOEXW)
    startup.lpAttributeList = ctypes.cast(attributes, ctypes.c_void_p)
    process = PROCESS_INFORMATION()
    command = ctypes.create_unicode_buffer(f'"{python}" "{workspace / "worker.py"}"')
    created = kernel32.CreateProcessW(
        None,
        command,
        None,
        None,
        False,
        0x08000000 | 0x00080000 | 0x00000004,  # NO_WINDOW | EXTENDED | SUSPENDED
        None,
        str(workspace),
        ctypes.byref(startup),
        ctypes.byref(process),
    )
    if not created:
        raise OSError(f"контейнер не запустил проверку ({ctypes.get_last_error()})")
    job = kernel32.CreateJobObjectW(None, None)
    if job:
        kernel32.AssignProcessToJobObject(job, process.hProcess)
    kernel32.ResumeThread(process.hThread)
    waited = kernel32.WaitForSingleObject(process.hProcess, int(timeout * 1000))
    if waited != 0:
        kernel32.TerminateProcess(process.hProcess, 1)
    code = wintypes.DWORD()
    kernel32.GetExitCodeProcess(process.hProcess, ctypes.byref(code))
    kernel32.CloseHandle(process.hThread)
    kernel32.CloseHandle(process.hProcess)
    if job:
        kernel32.CloseHandle(job)
    kernel32.DeleteProcThreadAttributeList(attributes)
    if waited != 0:
        return {"ok": False, "detail": "Проверка не уложилась во время и остановлена."}
    if code.value != 0:
        return {"ok": False, "detail": "Проверка в контейнере Windows остановилась. Результат не принимаю."}
    return {"ok": True}
