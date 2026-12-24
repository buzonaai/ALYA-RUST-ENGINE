"""Screenshots: a predictable folder, a real file on disk, and a check that the file can be read back."""

from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path


def known_pictures_folder() -> Path | None:
    """The real Pictures folder as Windows knows it (follows OneDrive or moved folders). Windows only; None elsewhere."""
    if os.name != "nt":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        class GUID(ctypes.Structure):
            _fields_ = [("Data1", wintypes.DWORD), ("Data2", wintypes.WORD), ("Data3", wintypes.WORD),
                        ("Data4", ctypes.c_ubyte * 8)]

        # FOLDERID_Pictures
        guid = GUID(0x33E28130, 0x4E1E, 0x4676, (ctypes.c_ubyte * 8)(0x83, 0x5A, 0x98, 0x39, 0x5C, 0x3B, 0xC3, 0xBB))
        out = ctypes.c_wchar_p()
        shell32 = ctypes.WinDLL("shell32")
        if shell32.SHGetKnownFolderPath(ctypes.byref(guid), 0, None, ctypes.byref(out)) != 0 or not out.value:
            return None
        value = out.value
        ctypes.WinDLL("ole32").CoTaskMemFree(out)
        return Path(value)
    except Exception:
        return None


def screenshot_folder(pictures: Path | None = None) -> Path:
    base = pictures or known_pictures_folder() or (Path.home() / "Pictures")
    return Path(base) / "Alya" / "Screenshots"


def file_name(now: datetime) -> str:
    return f"alya_{now:%Y%m%d_%H%M%S}.png"


def save_and_verify(img, folder: Path, now: datetime) -> tuple[bool, Path, str]:
    """Write the picture, then check the file exists, is not empty, and can be opened. Returns (ok, path, reason)."""
    path = Path(folder) / file_name(now)
    try:
        Path(folder).mkdir(parents=True, exist_ok=True)
        img.save(path, "PNG")
    except OSError as err:
        return False, path, f"Windows would not write the file ({err.strerror or type(err).__name__})."
    try:
        if path.stat().st_size <= 0:
            return False, path, "the file was created but is empty."
        from PIL import Image
        with Image.open(path) as check:
            check.verify()
    except Exception as err:
        return False, path, f"the file could not be read back ({type(err).__name__})."
    return True, path.resolve(), ""


def capture_and_save(img, now: datetime | None = None, folder: Path | None = None) -> tuple[bool, Path, str]:
    return save_and_verify(img, folder or screenshot_folder(), now or datetime.now())
