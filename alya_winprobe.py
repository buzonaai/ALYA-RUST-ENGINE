"""Reads the text of a window's edit control (Windows only). Returns None when there is no readable control, or when
not on Windows. Uses only the standard WM_GETTEXT message; it changes nothing in the window."""

from __future__ import annotations

import ctypes
import os
from ctypes import wintypes

WM_GETTEXT = 0x000D
WM_GETTEXTLENGTH = 0x000E
EDIT_CLASSES = ("edit", "richedit20w", "richedit20a", "richedit50w", "richeditd2dpt")


def edit_text(hwnd) -> str | None:
    if os.name != "nt" or not hwnd:
        return None
    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
    except OSError:
        return None
    user32.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.SendMessageW.restype = wintypes.LPARAM
    enum_proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    found = []

    def visit(child, _):
        name = ctypes.create_unicode_buffer(256)
        user32.GetClassNameW(child, name, 256)
        if name.value.lower() in EDIT_CLASSES:
            found.append(child)
            return False                       # stop enumerating
        return True

    callback = enum_proc(visit)                # keep a reference while enumeration runs
    user32.EnumChildWindows(hwnd, callback, 0)
    if not found:
        return None
    child = found[0]
    length = int(user32.SendMessageW(child, WM_GETTEXTLENGTH, 0, 0))
    buf = ctypes.create_unicode_buffer(length + 1)
    user32.SendMessageW(child, WM_GETTEXT, length + 1, ctypes.addressof(buf))
    return buf.value
