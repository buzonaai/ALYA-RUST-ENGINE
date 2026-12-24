"""
alya_env.py - which Python Alya runs on. The one place that states the rule.

Alya runs on Python 3.12, 64-bit. Its audio and game packages (PyAudio 0.2.14 and pygame-ce 2.5.8,
pinned in requirements.txt) have ready-made Windows files for that version. Newer versions such as
Python 3.14 do not have them yet, so pip tries to compile the package and fails unless Microsoft
Visual Studio Build Tools are installed. Alya avoids that by refusing to start on other versions
with a message that says how to fix it.
"""
from __future__ import annotations

import struct
import sys

SUPPORTED_VERSION = (3, 12)


def check_python(version_info=None, pointer_bits: int | None = None) -> tuple[bool, str]:
    """Return (True, description) for a supported Python, or (False, what to do about it)."""
    info = sys.version_info if version_info is None else version_info
    bits = (struct.calcsize("P") * 8) if pointer_bits is None else pointer_bits
    found = f"{info[0]}.{info[1]}"
    if tuple(info[:2]) != SUPPORTED_VERSION:
        return False, (f"This is Python {found}. Alya needs Python 3.12, 64-bit. Run setup.bat: "
                       "it looks for Python 3.12 and tells you how to install it if it is missing.")
    if bits != 64:
        return False, ("This Python is 32-bit. Alya needs the 64-bit Python 3.12 installer "
                       "('Windows installer (64-bit)' on python.org).")
    return True, f"Python {found} (64-bit)"


def enforce_python(version_info=None, pointer_bits: int | None = None) -> None:
    """Stop at start-up with a clear message if the Python is not supported."""
    ok, message = check_python(version_info, pointer_bits)
    if not ok:
        raise SystemExit(message)
