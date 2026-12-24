"""Keyboard, window and launch safety for Alya (Phase 1 security fixes).

The pure functions here are tested on any system. foreground_window_info() uses Windows calls and
is NOT yet tested on Windows. If it cannot read the active window it returns None, and typing or key
presses are refused (fail closed).
"""

from __future__ import annotations

import os
import re

# Keys that open the Start menu, the Run box or search. Alya never presses them on request.
WINDOWS_KEYS = frozenset({"win", "winleft", "winright", "windows", "window", "super", "lwin", "rwin"})

# Programs where typed text or key presses could run commands.
SENSITIVE_EXES = frozenset({
    "cmd.exe", "powershell.exe", "pwsh.exe", "windowsterminal.exe", "wt.exe", "conhost.exe",
    "bash.exe", "wsl.exe",   # Alya's own windows (python/pythonw) are NOT terminals: they are not listed
    "startmenuexperiencehost.exe", "searchhost.exe", "searchapp.exe",
})
SENSITIVE_TITLES = ("command prompt", "powershell", "administrator:")
RUN_BOX_CLASS = "#32770"

SECRET_ENV = re.compile(r"(KEY|TOKEN|SECRET|PASSWORD|PASSWD|CREDENTIAL|AUTH|COOKIE)", re.IGNORECASE)
_PLAIN_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9 _.+\-]{0,120}")
_URI = re.compile(r"[a-z][a-z0-9+.\-]+:[^\s&|<>^%!\"'`;$()]*", re.IGNORECASE)


def window_refusal(window: dict | None, action: str) -> str | None:
    if window is None:
        return f"I can't tell which window is active, so I won't {action} anything."
    if is_sensitive_window(window):
        return f"I won't {action} in a terminal or the Run box. Please do that yourself."
    return None


def typing_refusal(window: dict | None) -> str | None:
    return window_refusal(window, "type")


def keys_refusal(keys: str, window: dict | None) -> str | None:
    parts = [p for p in re.split(r"[\s+]+", (keys or "").lower()) if p and p != "plus"]
    if any(p in WINDOWS_KEYS for p in parts):
        return "I don't press the Windows key, because it opens the Start menu and the Run box."
    return window_refusal(window, "press keys")


def is_sensitive_window(window: dict) -> bool:
    exe = (window.get("exe") or "").lower()
    title = (window.get("title") or "").lower()
    if exe in SENSITIVE_EXES:
        return True
    if window.get("class") == RUN_BOX_CLASS and title.strip() == "run":
        return True
    return any(word in title for word in SENSITIVE_TITLES)


def plan_windows_launch(target: str, is_existing_path: bool = False) -> tuple[str, str]:
    """Decide how Windows starts a target. Returns (method, value): startfile, cmd or refuse."""
    text = (target or "").strip()
    if not text:
        return ("refuse", "")
    if is_existing_path:
        return ("startfile", text)
    if _URI.fullmatch(text):
        return ("startfile", text)
    if _PLAIN_NAME.fullmatch(text):
        return ("cmd", text)
    return ("refuse", text)


def powershell_start(target: str, is_existing_path: bool = False,
                     base_env: dict | None = None) -> tuple[list[str], dict]:
    """Argument list and environment for starting a target through PowerShell.

    The target is passed as an environment variable, never pasted into the command text, so quotes
    or other characters in it cannot change what PowerShell runs. Raises ValueError if refused.
    """
    method, value = plan_windows_launch(target, is_existing_path)
    if method == "refuse":
        raise ValueError("refused launch target")
    source = os.environ if base_env is None else base_env
    env = {k: v for k, v in source.items() if not SECRET_ENV.search(k)}
    env["ALYA_LAUNCH_TARGET"] = value
    argv = ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command",
            "Start-Process $env:ALYA_LAUNCH_TARGET"]
    return argv, env


def foreground_window_info() -> dict | None:
    """Title, window class and program name of the active window (Windows only). None if unknown."""
    if os.name != "nt":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.WinDLL("user32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        user32.GetForegroundWindow.restype = wintypes.HWND
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return None
        length = user32.GetWindowTextLengthW(hwnd)
        title = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, title, length + 1)
        window_class = ctypes.create_unicode_buffer(256)
        user32.GetClassNameW(hwnd, window_class, 256)
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        exe = ""
        handle = kernel32.OpenProcess(0x1000, False, pid.value)  # PROCESS_QUERY_LIMITED_INFORMATION
        if handle:
            try:
                size = wintypes.DWORD(1024)
                name = ctypes.create_unicode_buffer(1024)
                if kernel32.QueryFullProcessImageNameW(handle, 0, name, ctypes.byref(size)):
                    exe = os.path.basename(name.value).lower()
            finally:
                kernel32.CloseHandle(handle)
        return {"title": title.value, "class": window_class.value, "exe": exe}
    except Exception:
        return None
